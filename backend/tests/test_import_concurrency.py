"""Tests ensuring scaled arq workers never double-process a CSV import job."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from finance.core.mail import InMemoryMailer
from finance.modules.imports import router as imports_router
from finance.modules.imports.models import ImportStatus
from finance.modules.transactions.models import Transaction
from finance.worker import jobs as worker_jobs
from tests.fixtures.helpers import create_account, login_user


def _build_csv_bytes(total_rows: int) -> bytes:
    start = date(2025, 1, 1)
    lines = ["date,description,amount"]
    for idx in range(total_rows):
        booked_on = start + timedelta(days=idx % 28)
        amount_major = f"{-(100 + idx) / 100:.2f}"
        lines.append(f"{booked_on.isoformat()},Scaled row {idx:04d},{amount_major}")
    return ("\n".join(lines) + "\n").encode("utf-8")


class TestImportLockUnit:
    """Pure unit tests for advisory lock keying and arq job deduplication."""

    def test_import_job_lock_key_is_deterministic_signed_int64(self) -> None:
        job_a = str(uuid4())
        job_b = str(uuid4())

        key_a1 = worker_jobs.import_job_lock_key(job_a)
        key_a2 = worker_jobs.import_job_lock_key(job_a)
        key_b = worker_jobs.import_job_lock_key(job_b)

        assert key_a1 == key_a2
        assert key_a1 != key_b
        assert -(2**63) <= key_a1 < 2**63

    @pytest.mark.asyncio
    async def test_concurrent_worker_skips_when_advisory_lock_held(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A second worker that cannot acquire the advisory lock exits immediately."""
        called_execute = False

        async def _fake_get_engine() -> object:
            return object()

        @asynccontextmanager
        async def _lock_busy(_job_id: str) -> AsyncIterator[bool]:
            yield False

        async def _should_not_run(*args: Any, **kwargs: Any) -> dict[str, Any]:
            nonlocal called_execute
            called_execute = True
            return {"status": "done"}

        monkeypatch.setattr(worker_jobs, "get_worker_engine", _fake_get_engine)
        monkeypatch.setattr(worker_jobs, "_acquire_import_job_lock", _lock_busy)
        monkeypatch.setattr(worker_jobs, "_execute_locked_csv_import", _should_not_run)

        result = await worker_jobs._run_process_csv_import({}, str(uuid4()))

        assert result == {
            "status": "skipped",
            "reason": "Job is already locked by another worker",
        }
        assert called_execute is False

    @pytest.mark.asyncio
    async def test_create_import_enqueues_with_deterministic_arq_job_id(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """POST /api/imports must pass _job_id='import:<uuid>' to deduplicate in arq."""
        job_id = uuid4()
        user = SimpleNamespace(id=uuid4())
        account_id = uuid4()
        settings = SimpleNamespace(
            import_max_file_size_mb=5,
            import_upload_dir=str(tmp_path),
        )
        arq_pool = SimpleNamespace(enqueue_job=AsyncMock())
        callbacks: list[Any] = []

        fake_job = SimpleNamespace(id=job_id, status=ImportStatus.PENDING)
        fake_session = SimpleNamespace()
        fake_service = SimpleNamespace(
            repository=SimpleNamespace(session=fake_session),
            create_import_job=AsyncMock(return_value=fake_job),
        )
        fake_file = SimpleNamespace(
            read=AsyncMock(return_value=b"date,description,amount\n2025-01-01,Coffee,-3.50\n")
        )

        def _capture_callback(_session: Any, callback: Any) -> None:
            callbacks.append(callback)

        monkeypatch.setattr(imports_router, "enqueue_after_commit", _capture_callback)

        response = await imports_router.create_import(
            user=user,  # type: ignore[arg-type]
            settings=settings,  # type: ignore[arg-type]
            arq_pool=arq_pool,  # type: ignore[arg-type]
            service=fake_service,  # type: ignore[arg-type]
            file=fake_file,  # type: ignore[arg-type]
            account_id=account_id,
            mapping=json.dumps({"date": "date", "description": "description", "amount": "amount"}),
        )

        assert response.import_id == str(job_id)
        assert len(callbacks) == 1
        await callbacks[0]()

        arq_pool.enqueue_job.assert_awaited_once()
        kwargs = arq_pool.enqueue_job.await_args.kwargs
        assert kwargs["_job_id"] == f"import:{job_id}"
        assert kwargs["_queue_name"] == "finance"
        assert kwargs["job_id"] == str(job_id)


class TestImportConcurrencyIntegration:
    """Integration test simulating two workers racing on the same import job."""

    @pytest.mark.asyncio
    async def test_two_workers_racing_after_batch_0_commit_process_job_once(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Even after worker A commits batch 0 (releasing SELECT FOR UPDATE),
        worker B must skip via the session-level PostgreSQL advisory lock.
        """
        total_rows = 1200
        cookie = await login_user(async_client, in_memory_mailer, "concurrent-workers@test.com")
        account_id = await create_account(async_client, cookie, name="Concurrent Checking")

        mapping = json.dumps({"date": "date", "description": "description", "amount": "amount"})
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("concurrent_1200.csv", _build_csv_bytes(total_rows), "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])

        batch_0_committed = asyncio.Event()
        allow_worker_a_continue = asyncio.Event()
        real_process_batch = worker_jobs._process_batch
        batch_calls: list[int] = []

        async def paused_process_batch(
            session: Any,
            job: Any,
            batch: list[dict[str, str]],
            start_idx: int,
            *args: Any,
            **kwargs: Any,
        ) -> tuple[int, int, dict[str, str]]:
            batch_calls.append(start_idx)
            # Pause worker A right as batch 1 starts: batch 0 is ALREADY committed,
            # so row-level FOR UPDATE has already been released.
            if start_idx == worker_jobs.IMPORT_BATCH_SIZE:
                batch_0_committed.set()
                await allow_worker_a_continue.wait()
            return await real_process_batch(session, job, batch, start_idx, *args, **kwargs)

        monkeypatch.setattr(worker_jobs, "_process_batch", paused_process_batch)

        worker_a = asyncio.create_task(worker_jobs.process_csv_import({}, str(job_id)))
        await asyncio.wait_for(batch_0_committed.wait(), timeout=10)

        try:
            # Worker B races while worker A is paused mid-job (status=RUNNING).
            result_b = await worker_jobs.process_csv_import({}, str(job_id))
            assert result_b["status"] == "skipped"
        finally:
            allow_worker_a_continue.set()

        result_a = await asyncio.wait_for(worker_a, timeout=30)
        assert result_a["status"] == ImportStatus.DONE
        assert result_a["processed"] == total_rows
        assert result_a["inserted"] == total_rows
        assert result_a["duplicates"] == 0

        # Each batch start index was processed exactly once (no double processing).
        assert batch_calls == [0, 500, 1000]

        async with session_factory() as session:
            total_count = await session.scalar(
                select(func.count(Transaction.id)).where(Transaction.account_id == account_id)
            )
            distinct_hash_count = await session.scalar(
                select(func.count(func.distinct(Transaction.import_hash))).where(
                    Transaction.account_id == account_id
                )
            )

        assert total_count == total_rows
        assert distinct_hash_count == total_rows
