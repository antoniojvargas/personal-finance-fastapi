import asyncio
import time
from enum import StrEnum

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


async def check_postgres(engine: AsyncEngine, timeout: float = 2.0) -> DependencyHealth:
    """Check PostgreSQL connectivity with SELECT 1."""
    start = time.perf_counter()
    try:
        async with asyncio.timeout(timeout):
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        latency = (time.perf_counter() - start) * 1000
        return DependencyHealth(
            name="postgres",
            status=HealthStatus.HEALTHY,
            latency_ms=round(latency, 2),
        )
    except TimeoutError:
        return DependencyHealth(
            name="postgres",
            status=HealthStatus.UNHEALTHY,
            error=f"Timeout after {timeout}s",
        )
    except Exception as e:
        latency = (time.perf_counter() - start) * 1000
        return DependencyHealth(
            name="postgres",
            status=HealthStatus.UNHEALTHY,
            latency_ms=round(latency, 2),
            error=str(e),
        )


async def check_redis(redis_url: str, timeout: float = 2.0) -> DependencyHealth:
    """Check Redis connectivity with PING."""
    start = time.perf_counter()
    client = None
    try:
        client = redis.from_url(redis_url, socket_connect_timeout=timeout, socket_timeout=timeout)  # type: ignore[no-untyped-call]
        async with asyncio.timeout(timeout):
            await client.ping()
        latency = (time.perf_counter() - start) * 1000
        return DependencyHealth(
            name="redis",
            status=HealthStatus.HEALTHY,
            latency_ms=round(latency, 2),
        )
    except TimeoutError:
        return DependencyHealth(
            name="redis",
            status=HealthStatus.UNHEALTHY,
            error=f"Timeout after {timeout}s",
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


async def health_check(timeout: float = 2.0) -> HealthCheckResult:
    """Run all health checks."""
    settings = get_settings()

    # Run checks concurrently
    postgres_task = check_postgres(get_engine(), timeout)
    redis_task = check_redis(settings.resolved_redis_url, timeout)

    postgres_health, redis_health = await asyncio.gather(postgres_task, redis_task)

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
