"""Tests for /api/health/live, /api/health/ready, and worker Redis heartbeat."""

from __future__ import annotations

from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from finance.core.health import (
    WORKER_HEARTBEAT_KEY,
    WORKER_HEARTBEAT_TTL_SECONDS,
    DependencyHealth,
    HealthStatus,
    check_worker_heartbeat,
)
from finance.core.sessions import SessionManager
from finance.worker import jobs as worker_jobs


class _FixedClock:
    def __init__(self, instant: datetime) -> None:
        self._instant = instant

    def now(self) -> datetime:
        return self._instant

    def today(self, tz: str = "UTC") -> date:
        return self._instant.date()


async def test_health_live_returns_200_without_external_checks(
    async_client: AsyncClient,
) -> None:
    with (
        patch("finance.core.health.check_postgres", AsyncMock()) as mock_pg,
        patch("finance.core.health.check_redis", AsyncMock()) as mock_redis,
        patch("finance.core.health.check_worker_heartbeat", AsyncMock()) as mock_worker,
    ):
        resp = await async_client.get("/api/health/live")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "alive"
    assert isinstance(body["timestamp"], float)
    mock_pg.assert_not_called()
    mock_redis.assert_not_called()
    mock_worker.assert_not_called()


async def test_health_ready_returns_503_when_worker_heartbeat_missing(
    async_client: AsyncClient,
    session_manager: SessionManager,
) -> None:
    await session_manager.redis.delete(WORKER_HEARTBEAT_KEY)
    resp = await async_client.get("/api/health/ready")

    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "unhealthy"
    deps = {d["name"]: d for d in body["dependencies"]}
    assert deps["postgres"]["status"] == "healthy"
    assert deps["redis"]["status"] == "healthy"
    assert deps["worker"]["status"] == "unhealthy"
    assert deps["worker"]["error"] == "Worker heartbeat missing or expired"


async def test_health_ready_returns_200_when_worker_heartbeat_present(
    async_client: AsyncClient,
    session_manager: SessionManager,
) -> None:
    await session_manager.redis.set(WORKER_HEARTBEAT_KEY, "2026-01-01T00:00:00+00:00", ex=90)
    try:
        resp = await async_client.get("/api/health/ready")
    finally:
        await session_manager.redis.delete(WORKER_HEARTBEAT_KEY)

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    deps = {d["name"]: d for d in body["dependencies"]}
    assert deps["postgres"]["status"] == "healthy"
    assert deps["redis"]["status"] == "healthy"
    assert deps["worker"]["status"] == "healthy"


async def test_health_endpoint_unchanged_without_worker_heartbeat(
    async_client: AsyncClient,
    session_manager: SessionManager,
) -> None:
    await session_manager.redis.delete(WORKER_HEARTBEAT_KEY)
    resp = await async_client.get("/api/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert [d["name"] for d in body["dependencies"]] == ["postgres", "redis"]


async def test_worker_heartbeat_lifecycle_writes_ttl_and_cleans_up(
    session_manager: SessionManager,
    redis_url: str,
) -> None:
    fixed = _FixedClock(datetime(2026, 5, 10, 12, 0, tzinfo=UTC))
    ctx = {"clock": fixed}

    await worker_jobs.close_redis_client()
    await session_manager.redis.delete(WORKER_HEARTBEAT_KEY)
    try:
        with (
            patch("finance.worker.jobs.configure_logging"),
            patch("finance.worker.jobs.configure_telemetry"),
            patch("finance.worker.jobs.shutdown_telemetry"),
            patch("finance.worker.jobs.close_worker_engine", AsyncMock()),
        ):
            await worker_jobs.startup_worker(ctx)
            try:
                stored = await session_manager.redis.get(WORKER_HEARTBEAT_KEY)
                ttl = await session_manager.redis.ttl(WORKER_HEARTBEAT_KEY)
                assert stored == "2026-05-10T12:00:00+00:00"
                assert 0 < ttl <= WORKER_HEARTBEAT_TTL_SECONDS

                dep = await check_worker_heartbeat(redis_url)
                assert dep.name == "worker"
                assert dep.status == HealthStatus.HEALTHY
            finally:
                await worker_jobs.shutdown_worker(ctx)

        assert await session_manager.redis.get(WORKER_HEARTBEAT_KEY) is None
        dep_after = await check_worker_heartbeat(redis_url)
        assert dep_after.status == HealthStatus.UNHEALTHY
    finally:
        await worker_jobs.close_redis_client()
        await session_manager.redis.delete(WORKER_HEARTBEAT_KEY)


@pytest.mark.asyncio
async def test_check_worker_heartbeat_handles_redis_error() -> None:
    fake_client = AsyncMock()
    fake_client.get = AsyncMock(side_effect=ConnectionError("redis unreachable"))
    fake_client.aclose = AsyncMock()

    with patch("finance.core.health.redis.from_url", return_value=fake_client):
        result = await check_worker_heartbeat("redis://invalid:6379/0")

    assert isinstance(result, DependencyHealth)
    assert result.name == "worker"
    assert result.status == HealthStatus.UNHEALTHY
    assert result.error == "redis unreachable"
    fake_client.aclose.assert_awaited_once()
