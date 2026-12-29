"""Pytest bootstrap: set test env vars before imports and load modular fixtures."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import pytest

# Set test environment BEFORE any finance or fixture module imports
os.environ.setdefault("PYTHONASYNCIODEBUG", "1")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-chars-long")
os.environ.setdefault("SMTP_HOST", "localhost")
os.environ.setdefault("SMTP_PORT", "1025")
os.environ.setdefault("SMTP_USER", "test")
os.environ.setdefault("SMTP_PASSWORD", "test")
os.environ.setdefault("MAIL_FROM", "noreply@test.local")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5173")
os.environ.setdefault(
    "IMPORT_UPLOAD_DIR", str(Path(tempfile.gettempdir()) / "finance-test-uploads")
)

pytest_plugins = [
    "tests.fixtures.environment",
    "tests.fixtures.database",
    "tests.fixtures.app",
    "tests.fixtures.factories",
]


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart(session: pytest.Session) -> None:
    """Start shared Postgres/Redis containers once on the xdist controller if needed."""
    config = session.config
    if hasattr(config, "workerinput"):
        return
    if getattr(config.option, "collectonly", False):
        return
    if not config.getoption("numprocesses", default=None):
        return

    from tests.fixtures.environment import get_docker_compose_urls

    compose_db, compose_redis = get_docker_compose_urls()
    if compose_db and compose_redis:
        return

    from testcontainers.postgres import PostgresContainer
    from testcontainers.redis import RedisContainer

    pg = PostgresContainer("postgres:16")
    pg.start()
    rd = RedisContainer("redis:7")
    try:
        rd.start()
    except Exception:
        pg.stop()
        raise

    config._xdist_containers = (pg, rd)  # type: ignore[attr-defined]
    os.environ["TEST_DATABASE_URL"] = (
        f"postgresql+asyncpg://{pg.username}:{pg.password}"
        f"@{pg.get_container_host_ip()}:{pg.get_exposed_port(5432)}/{pg.dbname}"
    )
    os.environ["TEST_REDIS_URL"] = (
        f"redis://{rd.get_container_host_ip()}:{rd.get_exposed_port(6379)}/0"
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Stop shared containers started on the xdist controller."""
    containers: tuple[Any, Any] | None = getattr(session.config, "_xdist_containers", None)
    if not containers:
        return
    pg, rd = containers
    try:
        rd.stop()
    finally:
        pg.stop()
