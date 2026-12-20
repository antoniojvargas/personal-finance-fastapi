import time
import uuid
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from finance.core.logging import get_logger, request_id_var

logger = get_logger(__name__)

# Type alias for ASGI send callable
SendCallable = Callable[[MutableMapping[str, Any]], Awaitable[None]]

# Headers that should never be logged
SENSITIVE_HEADERS = {
    "cookie",
    "set-cookie",
    "authorization",
    "proxy-authorization",
    "x-csrf-token",
    "x-xsrf-token",
}


def _filter_headers(headers: list[tuple[bytes, bytes]]) -> list[tuple[str, str]]:
    """Filter out sensitive headers from logging."""
    filtered = []
    for key, value in headers:
        key_str = key.decode("latin-1").lower()
        if key_str not in SENSITIVE_HEADERS:
            filtered.append((key_str, value.decode("latin-1")))
    return filtered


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


class AccessLogMiddleware:
    """
    Pure ASGI middleware for access logging with sensitive header filtering.

    Logs request/response info but NEVER includes:
    - Cookie
    - Set-Cookie
    - Authorization (and Proxy-Authorization)
    - CSRF/XSRF tokens
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        Request(scope, receive)  # Validate scope
        start_time = time.perf_counter()

        # Capture request info (filtered)
        client_host = scope.get("client", ("unknown", 0))[0]
        method = scope.get("method", "UNKNOWN")
        path = scope.get("path", "/")
        query_string = scope.get("query_string", b"").decode("latin-1")
        full_path = f"{path}?{query_string}" if query_string else path

        # Filter request headers
        request_headers = _filter_headers(list(scope.get("headers", [])))

        async def send_wrapper(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                status_code = message["status"]
                # Filter response headers
                response_headers = _filter_headers(list(message.get("headers", [])))

                # Calculate duration
                duration_ms = (time.perf_counter() - start_time) * 1000

                # Log access
                logger.info(
                    "http_request",
                    method=method,
                    path=full_path,
                    status_code=status_code,
                    duration_ms=round(duration_ms, 2),
                    client_host=client_host,
                    request_headers=request_headers,
                    response_headers=response_headers,
                )
            await send(message)

        await self.app(scope, receive, send_wrapper)


def add_access_log_middleware(app: ASGIApp) -> ASGIApp:
    """Factory to add access log middleware to an ASGI app."""
    return AccessLogMiddleware(app)


class SecurityHeadersMiddleware:
    """
    Pure ASGI middleware for adding security headers to responses.

    Adds the following headers:
    - X-Content-Type-Options: nosniff
    - X-Frame-Options: DENY
    - X-XSS-Protection: 1; mode=block
    - Referrer-Policy: strict-origin-when-cross-origin
    - Permissions-Policy: geolocation=(), microphone=(), camera=()
    - Strict-Transport-Security (only in production with HTTPS)
    - Content-Security-Policy (restrictive default)
    """

    def __init__(self, app: ASGIApp, is_production: bool = False) -> None:
        self.app = app
        self.is_production = is_production

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))

                # Security headers
                security_headers = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"x-xss-protection", b"1; mode=block"),
                    (b"referrer-policy", b"strict-origin-when-cross-origin"),
                    (b"permissions-policy", b"geolocation=(), microphone=(), camera=()"),
                ]

                # HSTS only in production with HTTPS
                if self.is_production:
                    security_headers.append(
                        (b"strict-transport-security", b"max-age=31536000; includeSubDomains")
                    )

                # CSP - restrictive by default
                csp = (
                    "default-src 'self'; "
                    "script-src 'self'; "
                    "style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; "
                    "font-src 'self'; "
                    "connect-src 'self'; "
                    "frame-ancestors 'none'; "
                    "base-uri 'self'; "
                    "form-action 'self'"
                )
                security_headers.append((b"content-security-policy", csp.encode()))

                # Add security headers (avoid duplicates)
                existing_headers = {k.lower(): v for k, v in headers}
                for key, value in security_headers:
                    if key.lower() not in existing_headers:
                        headers.append((key, value))

                message["headers"] = headers

            await send(message)

        await self.app(scope, receive, send_wrapper)


def add_security_headers_middleware(app: ASGIApp, is_production: bool = False) -> ASGIApp:
    """Factory to add security headers middleware to an ASGI app."""
    return SecurityHeadersMiddleware(app, is_production)
