import asyncio
import time
from collections.abc import Coroutine
from enum import StrEnum
from typing import Any

import redis.asyncio as redis
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from finance.core.config import get_settings
from finance.core.logging import get_logger
from finance.db.engine import get_engine

logger = get_logger(__name__)


class HealthStatus(StrEnum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"


class DependencyHealth(BaseModel):
    name: str
    status: HealthStatus
    latency_ms: float | None = None
    error: str | None = None


class HealthCheckResult(BaseModel):
    status: HealthStatus
    dependencies: list[DependencyHealth] = Field(default_factory=list)
    timestamp: float = Field(default_factory=time.time)


HEALTH_CHECK_TIMEOUT_SECONDS = 2.0


async def _run_check_with_timeout(
    name: str,
    coro: Coroutine[Any, Any, DependencyHealth],
) -> DependencyHealth:
    """Run a dependency health check bounded by HEALTH_CHECK_TIMEOUT_SECONDS."""
    try:
        async with asyncio.timeout(HEALTH_CHECK_TIMEOUT_SECONDS):
            return await coro
    except TimeoutError:
        return DependencyHealth(
            name=name,
            status=HealthStatus.UNHEALTHY,
            error=f"Timeout after {HEALTH_CHECK_TIMEOUT_SECONDS}s",
        )


async def check_postgres(engine: AsyncEngine) -> DependencyHealth:
    """Check PostgreSQL connectivity with SELECT 1."""
    start = time.perf_counter()
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        latency = (time.perf_counter() - start) * 1000
        return DependencyHealth(
            name="postgres",
            status=HealthStatus.HEALTHY,
            latency_ms=round(latency, 2),
        )
    except Exception as e:
        latency = (time.perf_counter() - start) * 1000
        return DependencyHealth(
            name="postgres",
            status=HealthStatus.UNHEALTHY,
            latency_ms=round(latency, 2),
            error=str(e),
        )


async def check_redis(redis_url: str) -> DependencyHealth:
    """Check Redis connectivity with PING."""
    start = time.perf_counter()
    client = None
    try:
        client = redis.from_url(
            redis_url,
            socket_connect_timeout=HEALTH_CHECK_TIMEOUT_SECONDS,
            socket_timeout=HEALTH_CHECK_TIMEOUT_SECONDS,
        )  # type: ignore[no-untyped-call]
        await client.ping()
        latency = (time.perf_counter() - start) * 1000
        return DependencyHealth(
            name="redis",
            status=HealthStatus.HEALTHY,
            latency_ms=round(latency, 2),
        )
    except Exception as e:
        latency = (time.perf_counter() - start) * 1000
        return DependencyHealth(
            name="redis",
            status=HealthStatus.UNHEALTHY,
            latency_ms=round(latency, 2),
            error=str(e),
        )
    finally:
        if client:
            await client.close()


async def health_check() -> HealthCheckResult:
    """Run all health checks concurrently with per-dependency timeout."""
    settings = get_settings()

    postgres_health, redis_health = await asyncio.gather(
        _run_check_with_timeout("postgres", check_postgres(get_engine())),
        _run_check_with_timeout("redis", check_redis(settings.resolved_redis_url)),
    )

    dependencies = [postgres_health, redis_health]
    overall_status = HealthStatus.HEALTHY

    for dep in dependencies:
        if dep.status == HealthStatus.UNHEALTHY:
            overall_status = HealthStatus.UNHEALTHY
            logger.warning("health_check_failed", dependency=dep.name, error=dep.error)

    return HealthCheckResult(
        status=overall_status,
        dependencies=dependencies,
        timestamp=time.time(),
    )
