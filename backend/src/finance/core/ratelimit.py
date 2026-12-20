"""Rate limiting utilities using Redis with sliding window."""

from __future__ import annotations

from fastapi import Request

from finance.core.config import get_settings
from finance.core.sessions import get_session_manager


class RateLimitExceeded(Exception):
    """Raised when rate limit is exceeded."""

    def __init__(self, limit: int, window_seconds: int, retry_after: int) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.retry_after = retry_after
        super().__init__(f"Rate limit exceeded: {limit} requests per {window_seconds}s")


async def check_rate_limit(
    key: str,
    limit: int,
    window_seconds: int,
) -> tuple[bool, int]:
    """
    Check and increment rate limit counter atomically.

    Uses Redis pipeline: INCR + EXPIRE (if new key).

    Returns (allowed, retry_after_seconds).
    If allowed=False, retry_after is seconds until window resets.
    """
    session_manager = get_session_manager()
    redis = session_manager.redis

    # Use a pipeline for atomic INCR + conditional EXPIRE
    pipe = redis.pipeline()
    pipe.incr(key)
    pipe.ttl(key)
    results = await pipe.execute()

    current_count = results[0]
    ttl = results[1]

    if current_count == 1:
        # First request in this window - set expiry
        await redis.expire(key, window_seconds)
        ttl = window_seconds

    if current_count > limit:
        # Rate limited - return retry_after based on TTL
        retry_after = max(ttl, 1) if ttl > 0 else window_seconds
        return False, retry_after

    return True, 0


async def get_client_ip(request: Request) -> str:
    """Extract client IP from request, considering proxies."""
    # Check X-Forwarded-For header (from reverse proxy)
    forwarded_for = request.headers.get("x-forwarded-for")
    if forwarded_for:
        # Take the first IP (original client)
        return forwarded_for.split(",")[0].strip()

    # Check X-Real-IP header (from nginx)
    real_ip = request.headers.get("x-real-ip")
    if real_ip:
        return real_ip

    # Fallback to client host
    if request.client:
        return request.client.host

    return "unknown"


async def rate_limit_magic_link(request: Request, email: str) -> None:
    """
    Check rate limits for magic link request.

    Limits:
    - Per email: 5 per hour (configurable)
    - Per IP: 20 per hour (configurable)

    Raises RateLimitExceeded if either limit is exceeded.
    """
    settings = get_settings()

    # Per-email limit
    email_key = f"ratelimit:magic_link:email:{email.lower()}"
    allowed, retry_after = await check_rate_limit(
        email_key,
        settings.magic_link_rate_limit_per_email_per_hour,
        3600,  # 1 hour
    )
    if not allowed:
        raise RateLimitExceeded(
            limit=settings.magic_link_rate_limit_per_email_per_hour,
            window_seconds=3600,
            retry_after=retry_after,
        )

    # Per-IP limit
    ip = await get_client_ip(request)
    ip_key = f"ratelimit:magic_link:ip:{ip}"
    allowed, retry_after = await check_rate_limit(
        ip_key,
        settings.magic_link_rate_limit_per_ip_per_hour,
        3600,  # 1 hour
    )
    if not allowed:
        raise RateLimitExceeded(
            limit=settings.magic_link_rate_limit_per_ip_per_hour,
            window_seconds=3600,
            retry_after=retry_after,
        )
