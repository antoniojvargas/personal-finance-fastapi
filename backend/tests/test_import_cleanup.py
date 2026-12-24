"""Tests for uploaded CSV cleanup on completion/failure and 24h orphan cron (H6)."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from finance.core.config import get_settings
from finance.core.mail import InMemoryMailer
from finance.modules.imports.models import ImportJob, ImportStatus
from finance.worker import jobs as worker_jobs


class FakeClock:
    """Controllable UTC clock for testing orphan cleanup thresholds."""

    def __init__(self, current: datetime) -> None:
        self._current = current.astimezone(UTC)

    def now(self) -> datetime:
        return self._current

    def today(self, tz: str = "UTC") -> date:
        from zoneinfo import ZoneInfo

        return self._current.astimezone(ZoneInfo(tz)).date()

    def advance(self, delta: timedelta) -> None:
        self._current += delta


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202

    emails = mailer.get_emails_for(email)
    assert emails
    content = emails[0].text or emails[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match
    resp = await client.post("/api/auth/verify", json={"token": match.group(1)})
    assert resp.status_code == 200
    return resp.cookies["session"]


async def _create_account(client: AsyncClient, cookie: str) -> UUID:
    resp = await client.post(
        "/api/accounts",
        json={"name": "Cleanup Checking", "type": "checking", "currency": "EUR"},
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    return UUID(resp.json()["id"])


async def _get_job_file_path(session_factory: Any, job_id: UUID) -> Path:
    async with session_factory() as session:
        job = await session.scalar(select(ImportJob).where(ImportJob.id == job_id))
        assert job is not None
        assert job.file_path is not None
        return Path(job.file_path)


class TestImportFileCleanupOnFinish:
    """Uploaded CSV files must be removed on terminal outcomes and kept on retries."""

    @pytest.mark.asyncio
    async def test_file_deleted_on_successful_import(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "cleanup-ok@test.com")
        account_id = await _create_account(async_client, cookie)

        csv_bytes = b"date,description,amount\n2025-01-10,Coffee,-3.50\n"
        mapping = json.dumps({"date": "date", "description": "description", "amount": "amount"})
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("ok.csv", csv_bytes, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])
        file_path = await _get_job_file_path(session_factory, job_id)
        assert file_path.exists()

        result = await worker_jobs.process_csv_import({}, str(job_id))
        assert result["status"] == ImportStatus.DONE
        assert not file_path.exists()

        status_resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        assert status_resp.status_code == 200
        assert status_resp.json()["file_path"] is None

    @pytest.mark.asyncio
    async def test_file_deleted_on_failed_import_all_rows_invalid(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "cleanup-fail@test.com")
        account_id = await _create_account(async_client, cookie)

        csv_bytes = b"date,description,amount\nnot-a-date,Bad row,abc\n"
        mapping = json.dumps({"date": "date", "description": "description", "amount": "amount"})
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("bad.csv", csv_bytes, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])
        file_path = await _get_job_file_path(session_factory, job_id)
        assert file_path.exists()

        result = await worker_jobs.process_csv_import({}, str(job_id))
        assert result["status"] == ImportStatus.FAILED
        assert not file_path.exists()

    @pytest.mark.asyncio
    async def test_file_kept_on_retryable_error_and_deleted_on_final_attempt(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        cookie = await _login_user(async_client, in_memory_mailer, "cleanup-retry@test.com")
        account_id = await _create_account(async_client, cookie)

        csv_bytes = b"date,description,amount\n2025-01-10,Coffee,-3.50\n"
        mapping = json.dumps({"date": "date", "description": "description", "amount": "amount"})
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("retry.csv", csv_bytes, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])
        file_path = await _get_job_file_path(session_factory, job_id)
        assert file_path.exists()

        async def boom(*args: Any, **kwargs: Any) -> tuple[int, int, dict[str, str]]:
            raise RuntimeError("boom")

        monkeypatch.setattr(worker_jobs, "_process_batch", boom)

        with pytest.raises(RuntimeError, match="boom"):
            await worker_jobs.process_csv_import({"job_try": 1, "max_tries": 3}, str(job_id))
        assert file_path.exists()

        with pytest.raises(RuntimeError, match="boom"):
            await worker_jobs.process_csv_import({"job_try": 3, "max_tries": 3}, str(job_id))
        assert not file_path.exists()

        status_resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        assert status_resp.status_code == 200
        assert status_resp.json()["status"] == ImportStatus.FAILED
        assert status_resp.json()["file_path"] is None


class TestOrphanImportCleanupCron:
    """Periodic arq cron must remove orphan files older than 24h using Clock."""

    def test_cron_registered_in_worker_settings(self) -> None:
        from finance.worker.settings import WorkerSettings

        cron_jobs = WorkerSettings.cron_jobs or []
        assert any(
            getattr(job, "coroutine", None) is worker_jobs.cleanup_orphan_import_files
            for job in cron_jobs
        )

    @pytest.mark.asyncio
    async def test_cleanup_removes_only_orphans_and_stale_files_older_than_24h(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
    ) -> None:
        import asyncio

        cookie = await _login_user(async_client, in_memory_mailer, "cron-orphan@test.com")
        account_id = await _create_account(async_client, cookie)
        me_resp = await async_client.get("/api/auth/me", cookies={"session": cookie})
        user_id = UUID(me_resp.json()["id"])

        now = datetime(2026, 12, 24, 12, 0, 0, tzinfo=UTC)
        fake_clock = FakeClock(now)

        def _create_test_files() -> tuple[Path, Path, Path, Path]:
            upload_dir = Path(get_settings().import_upload_dir).resolve()
            upload_dir.mkdir(parents=True, exist_ok=True)

            def _write_with_age(name: str, age_hours: int) -> Path:
                path = upload_dir / name
                path.write_text("date,description,amount\n", encoding="utf-8")
                ts = (now - timedelta(hours=age_hours)).timestamp()
                os.utime(path, (ts, ts))
                return path

            return (
                _write_with_age("orphan-old.csv", 25),
                _write_with_age("orphan-fresh.csv", 23),
                _write_with_age("job-stale.csv", 25),
                _write_with_age("job-active.csv", 25),
            )

        old_orphan, fresh_orphan, stale_job_file, active_job_file = await asyncio.to_thread(
            _create_test_files
        )

        async with session_factory() as session:
            session.add(
                ImportJob(
                    user_id=user_id,
                    account_id=account_id,
                    status=ImportStatus.RUNNING,
                    file_path=str(stale_job_file),
                    mapping={},
                    created_at=now - timedelta(hours=25),
                    updated_at=now - timedelta(hours=25),
                )
            )
            session.add(
                ImportJob(
                    user_id=user_id,
                    account_id=account_id,
                    status=ImportStatus.RUNNING,
                    file_path=str(active_job_file),
                    mapping={},
                    created_at=now - timedelta(hours=25),
                    updated_at=now - timedelta(hours=1),
                )
            )
            await session.commit()

        result = await worker_jobs.cleanup_orphan_import_files({"clock": fake_clock})
        assert result["deleted"] >= 2

        assert not old_orphan.exists()
        assert not stale_job_file.exists()
        assert fresh_orphan.exists()
        assert active_job_file.exists()

        # Clean up surviving temp files created by this test.
        await asyncio.to_thread(fresh_orphan.unlink, True)
        await asyncio.to_thread(active_job_file.unlink, True)
