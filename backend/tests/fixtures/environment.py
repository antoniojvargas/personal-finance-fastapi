"""Environment, event loop, Redis container, and global cleanup fixtures."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
from collections.abc import AsyncGenerator, Generator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
import pytest_asyncio
from testcontainers.redis import RedisContainer

from finance.core.config import clear_settings_cache

SLOW_CALLBACK_DURATION_SECONDS = 0.05
_MAX_REDIS_DB_INDEX = 15


def worker_redis_db_index(worker_id: str) -> int:
    """Map pytest-xdist worker id to a dedicated Redis DB index."""
    if worker_id == "master":
        return 0
    if worker_id.startswith("gw") and worker_id[2:].isdigit():
        index = int(worker_id[2:]) + 1
        if index > _MAX_REDIS_DB_INDEX:
            raise ValueError(
                f"Worker {worker_id!r} exceeds default Redis DB limit (0..{_MAX_REDIS_DB_INDEX})"
            )
        return index
    raise ValueError(f"Unsupported pytest-xdist worker_id: {worker_id!r}")


def with_redis_db(url: str, db_index: int) -> str:
    """Return a Redis URL pointing to ``db_index`` while preserving auth/host/query."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, f"/{db_index}", parts.query, parts.fragment))


def get_docker_compose_urls() -> tuple[str | None, str | None]:
    """Get database/Redis URLs from env vars or docker-compose.test.yml if available.

    Returns (database_url, redis_url) or (None, None) if not using docker-compose.
    """
    test_db_url = os.environ.get("TEST_DATABASE_URL")
    test_redis_url = os.environ.get("TEST_REDIS_URL")
    if test_db_url and test_redis_url:
        return test_db_url, test_redis_url

    compose_file = Path(__file__).parent.parent.parent / "docker-compose.test.yml"
    if not compose_file.exists():
        return None, None

    try:
        result = subprocess.run(  # noqa: S603 -- static docker compose command in test harness
            ["docker", "compose", "-f", str(compose_file), "ps", "--format", "json"],  # noqa: S607 -- docker binary resolved from PATH
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            return None, None

        services = [json.loads(line) for line in result.stdout.strip().split("\n") if line]
        postgres_running = any(
            s.get("Service") == "postgres-test" and s.get("State") == "running" for s in services
        )
        redis_running = any(
            s.get("Service") == "redis-test" and s.get("State") == "running" for s in services
        )

        if postgres_running and redis_running:
            return (
                "postgresql+asyncpg://finance_test:test_password@localhost:5433/finance_test",
                "redis://localhost:6380/0",
            )
    except Exception:  # noqa: S110 -- fallback to testcontainers when compose is unavailable
        pass

    return None, None


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create event loop for session."""
    loop = asyncio.new_event_loop()
    loop.set_debug(True)
    loop.slow_callback_duration = SLOW_CALLBACK_DURATION_SECONDS
    yield loop
    loop.close()


@pytest_asyncio.fixture(autouse=True)
async def asyncio_debug_mode() -> AsyncGenerator[None, None]:
    """Enable asyncio debug mode and slow-callback threshold for every async test."""
    loop = asyncio.get_running_loop()
    previous_debug = loop.get_debug()
    previous_duration = loop.slow_callback_duration
    loop.set_debug(True)
    loop.slow_callback_duration = SLOW_CALLBACK_DURATION_SECONDS
    try:
        yield
    finally:
        loop.set_debug(previous_debug)
        loop.slow_callback_duration = previous_duration


@pytest.fixture(scope="session")
def redis_container() -> Generator[RedisContainer | None, None, None]:
    """Redis container for tests (only if not using docker-compose)."""
    _compose_db_url, _compose_redis_url = get_docker_compose_urls()
    if _compose_redis_url:
        yield None
        return

    with RedisContainer("redis:7") as container:
        yield container


@pytest.fixture(scope="session")
def base_redis_url(redis_container: RedisContainer | None) -> str:
    """Get base Redis URL from container, env vars, or docker-compose."""
    _, compose_redis_url = get_docker_compose_urls()
    if compose_redis_url:
        return compose_redis_url

    if redis_container is None:
        pytest.skip("No Redis available for tests")
    return f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}/0"


@pytest.fixture(scope="session")
def redis_url(base_redis_url: str, worker_id: str) -> str:
    """Get a per-worker Redis URL isolated by logical DB index."""
    return with_redis_db(base_redis_url, worker_redis_db_index(worker_id))


@pytest.fixture(scope="session", autouse=True)
def setup_settings(
    database_url: str, redis_url: str, worker_id: str
) -> Generator[None, None, None]:
    """Configure settings for tests with per-worker DB, Redis DB, and upload dir."""
    os.environ["DATABASE_URL"] = database_url
    os.environ["REDIS_URL"] = redis_url
    os.environ["IMPORT_UPLOAD_DIR"] = str(
        Path(tempfile.gettempdir()) / f"finance-test-uploads-{worker_id}"
    )
    clear_settings_cache()
    yield
    clear_settings_cache()


@pytest.fixture(autouse=True)
def restore_environment() -> Generator[None, None, None]:
    """Restore environment variables and clear cached settings after each test."""
    snapshot = dict(os.environ)
    yield
    os.environ.clear()
    os.environ.update(snapshot)
    clear_settings_cache()


@pytest_asyncio.fixture(autouse=True)
async def reset_global_clients() -> AsyncGenerator[None, None]:
    """Close global Redis/DB clients created per event loop in worker/modules."""
    yield
    from finance.core.event_publisher import close_event_publisher
    from finance.db.engine import close_db
    from finance.modules.websocket.router import close_redis_client as close_ws_redis
    from finance.worker.jobs import close_redis_client, close_worker_engine

    await close_redis_client()
    await close_worker_engine()
    await close_ws_redis()
    await close_event_publisher()
    await close_db()


@pytest.fixture(autouse=True)
async def clear_rate_limits(redis_url: str) -> AsyncGenerator[None, None]:
    """Clear rate limit keys before and after each test."""
    import redis.asyncio as redis

    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    keys = await client.keys("ratelimit:magic_link:*")
    if keys:
        await client.delete(*keys)
    await client.aclose()
    yield
    client = redis.from_url(redis_url, encoding="utf-8", decode_responses=True)  # type: ignore[no-untyped-call]
    keys = await client.keys("ratelimit:magic_link:*")
    if keys:
        await client.delete(*keys)
    await client.aclose()
