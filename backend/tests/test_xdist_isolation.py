"""Unit tests for pytest-xdist worker DB/Redis isolation helpers."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from tests.fixtures.database import (
    _ensure_template_database,
    _safe_identifier,
    with_database_name,
)
from tests.fixtures.environment import with_redis_db, worker_redis_db_index


@pytest.mark.parametrize(
    ("worker_id", "expected"),
    [
        ("master", 0),
        ("gw0", 1),
        ("gw1", 2),
        ("gw14", 15),
    ],
)
def test_worker_redis_db_index_maps_workers(worker_id: str, expected: int) -> None:
    assert worker_redis_db_index(worker_id) == expected


@pytest.mark.parametrize("bad_worker", ["gw15", "gw99", "worker-1"])
def test_worker_redis_db_index_rejects_invalid_or_out_of_range(bad_worker: str) -> None:
    with pytest.raises(ValueError):
        worker_redis_db_index(bad_worker)


def test_with_redis_db_preserves_auth_host_port_and_query() -> None:
    url = "redis://:secret@redis.local:6380/0?ssl=true"
    assert with_redis_db(url, 3) == "redis://:secret@redis.local:6380/3?ssl=true"


def test_with_database_name_preserves_auth_host_port_and_query() -> None:
    url = "postgresql+asyncpg://user:pass@localhost:5433/finance_test?ssl=require"
    assert (
        with_database_name(url, "finance_test_gw0")
        == "postgresql+asyncpg://user:pass@localhost:5433/finance_test_gw0?ssl=require"
    )


def test_safe_identifier_rejects_injection() -> None:
    assert _safe_identifier("finance_test_gw0") == "finance_test_gw0"
    with pytest.raises(ValueError):
        _safe_identifier('finance"; DROP DATABASE postgres; --')


def test_ensure_template_database_skips_when_already_ready(tmp_path: Path) -> None:
    lock_path = tmp_path / "template.lock"
    ready_path = lock_path.with_suffix(".ready")
    ready_path.write_text("run-123", encoding="utf-8")

    with patch("tests.fixtures.database.create_engine") as mock_engine:
        _ensure_template_database(
            "postgresql+asyncpg://u:p@localhost:5432/finance_test",
            "finance_test_template",
            lock_path,
            "run-123",
        )

    mock_engine.assert_not_called()
