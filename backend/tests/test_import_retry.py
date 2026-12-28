"""Tests for resumable, idempotent CSV import retries (H5 / Fase 4).

Written first (TDD red phase): a CSV import that fails during batch 3 and is
retried must resume cleanly, produce exact counters (processed, inserted,
duplicates), and leave zero duplicate transaction rows in PostgreSQL.
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from finance.core.domain_rules import normalize_description
from finance.core.mail import InMemoryMailer
from finance.modules.transactions.models import Transaction
from finance.worker import jobs as worker_jobs


async def _login_user(client: AsyncClient, mailer: InMemoryMailer, email: str) -> str:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202

    emails = mailer.get_emails_for(email)
    assert emails, f"No emails sent to {email}"
    content = emails[0].text or emails[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"

    resp = await client.post("/api/auth/verify", json={"token": match.group(1)})
    assert resp.status_code == 200
    return resp.cookies["session"]


async def _create_account(client: AsyncClient, cookie: str) -> UUID:
    resp = await client.post(
        "/api/accounts",
        json={"name": "Retry Checking", "type": "checking", "currency": "EUR"},
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    return UUID(resp.json()["id"])


def _build_csv_rows(total_rows: int) -> list[tuple[date, int, str]]:
    start = date(2025, 1, 1)
    return [
        (
            start + timedelta(days=idx % 28),
            -(100 + idx),
            f"Import row {idx:04d}",
        )
        for idx in range(total_rows)
    ]


def _render_csv(rows: list[tuple[date, int, str]]) -> bytes:
    lines = ["date,description,amount"]
    for booked_on, amount_minor, description in rows:
        amount_major = f"{amount_minor / 100:.2f}"
        lines.append(f"{booked_on.isoformat()},{description},{amount_major}")
    return ("\n".join(lines) + "\n").encode("utf-8")


async def _seed_existing_transactions(
    session_factory: Any,
    user_id: UUID,
    account_id: UUID,
    rows: list[tuple[date, int, str]],
    indices: list[int],
) -> None:
    async with session_factory() as session:
        for idx in indices:
            booked_on, amount_minor, description = rows[idx]
            norm_desc = normalize_description(description)
            import_hash = worker_jobs.compute_import_hash(
                booked_on, amount_minor, norm_desc, ordinal=1
            )
            session.add(
                Transaction(
                    user_id=user_id,
                    account_id=account_id,
                    booked_on=booked_on,
                    amount_minor=amount_minor,
                    description=description,
                    import_hash=import_hash,
                )
            )
        await session.commit()


class TestCSVImportRetryIdempotency:
    """Ensure retrying a CSV import after a mid-job failure is idempotent."""

    @pytest.mark.asyncio
    async def test_retry_after_batch_3_failure_has_exact_counters_and_no_duplicates(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        session_factory: Any,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A 1200-row import (3 batches: 500, 500, 200) failing in batch 3 must
        resume on retry and finish with exact counters and 1200 unique rows.
        """
        total_rows = 1200
        preexisting_batch_1_indices = list(range(0, 10))
        preexisting_batch_3_indices = list(range(1000, 1005))
        preexisting_indices = preexisting_batch_1_indices + preexisting_batch_3_indices
        expected_duplicates = len(preexisting_indices)
        expected_inserted = total_rows - expected_duplicates

        cookie = await _login_user(async_client, in_memory_mailer, "retry-batch3@test.com")
        account_id = await _create_account(async_client, cookie)

        me_resp = await async_client.get("/api/auth/me", cookies={"session": cookie})
        assert me_resp.status_code == 200
        user_id = UUID(me_resp.json()["id"])

        rows = _build_csv_rows(total_rows)
        await _seed_existing_transactions(
            session_factory, user_id, account_id, rows, preexisting_indices
        )

        mapping = json.dumps({"date": "date", "description": "description", "amount": "amount"})
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("retry_1200.csv", _render_csv(rows), "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])

        # Fail once when processing batch 3 (start_idx == 1000).
        real_process_batch = worker_jobs._process_batch
        failed_once = False

        async def fail_batch_3_once(
            session: Any,
            job: Any,
            batch: list[dict[str, str]],
            start_idx: int,
            *args: Any,
            **kwargs: Any,
        ) -> tuple[int, int, dict[str, str]]:
            nonlocal failed_once
            if start_idx == 1000 and not failed_once:
                failed_once = True
                raise RuntimeError("Simulated failure in batch 3")
            result: tuple[int, int, dict[str, str]] = await real_process_batch(
                session, job, batch, start_idx, *args, **kwargs
            )
            return result

        monkeypatch.setattr(worker_jobs, "_process_batch", fail_batch_3_once)

        class MockCtx:
            pass

        with pytest.raises(RuntimeError, match="Simulated failure in batch 3"):
            await worker_jobs.process_csv_import(MockCtx(), str(job_id))

        assert failed_once is True

        # Retry the same import job (simulating arq retry).
        retry_result = await worker_jobs.process_csv_import(MockCtx(), str(job_id))
        assert retry_result["status"] == "done"

        job_resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        assert job_resp.status_code == 200
        job = job_resp.json()

        assert job["status"] == "done"
        assert job["total"] == total_rows
        assert job["processed"] == total_rows
        assert job["inserted"] == expected_inserted
        assert job["duplicates"] == expected_duplicates
        assert job["errors"] == {}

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
