"""Integration tests for CSV imports with various bank formats."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

import pytest
from arq import create_pool
from httpx import AsyncClient

from finance.core.config import Settings
from finance.core.mail import InMemoryMailer
from finance.modules.imports.models import ImportJob, ImportStatus


FIXTURES_DIR = Path(__file__).parent / "fixtures" / "csv"


def _make_test_settings() -> Settings:
    """Create test settings with /tmp/uploads (called at test runtime)."""
    return Settings(
        app_env="test",
        database_url=os.environ["DATABASE_URL"],
        redis_url=os.environ["REDIS_URL"],
        secret_key=os.environ["SECRET_KEY"],
        smtp_host=os.environ["SMTP_HOST"],
        smtp_port=int(os.environ["SMTP_PORT"]),
        smtp_user=os.environ["SMTP_USER"],
        smtp_password=os.environ["SMTP_PASSWORD"],
        mail_from=os.environ["MAIL_FROM"],
        frontend_url=os.environ["FRONTEND_URL"],
        import_upload_dir="/tmp/uploads",
    )


# Patch get_settings at module level for all tests
_patch_get_settings = patch("finance.core.config.get_settings", side_effect=_make_test_settings)
_patch_get_settings.start()


def _read_fixture(name: str) -> bytes:
    return (FIXTURES_DIR / name).read_bytes()


async def _login_user(
    client: AsyncClient, mailer: InMemoryMailer, email: str
) -> str:
    mailer.clear()
    resp = await client.post("/api/auth/magic-link", json={"email": email})
    assert resp.status_code == 202

    emails = mailer.get_emails_for(email)
    assert emails, f"No emails sent to {email}"
    import re

    content = emails[0].text or emails[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email: {content[:200]}"
    token = match.group(1)

    resp = await client.post("/api/auth/verify", json={"token": token})
    assert resp.status_code == 200
    return resp.cookies["session"]


async def _create_account(
    client: AsyncClient, cookie: str, name: str = "Checking", currency: str = "EUR"
) -> UUID:
    resp = await client.post(
        "/api/accounts",
        json={"name": name, "type": "checking", "currency": currency, "opening_balance_minor": 0},
        cookies={"session": cookie},
    )
    assert resp.status_code == 201
    return UUID(resp.json()["id"])


async def _create_categories(
    client: AsyncClient, cookie: str
) -> dict[str, UUID]:
    """Create test categories and return name->id mapping."""
    categories = {}
    for name, kind in [
        ("Salary", "income"),
        ("Groceries", "expense"),
        ("Utilities", "expense"),
        ("Dining Out", "expense"),
        ("Rent", "expense"),
    ]:
        resp = await client.post(
            "/api/categories",
            json={"name": name, "kind": kind},
            cookies={"session": cookie},
        )
        assert resp.status_code == 201
        categories[name] = UUID(resp.json()["id"])
    return categories


async def _create_rules(
    client: AsyncClient, cookie: str, categories: dict[str, UUID]
) -> None:
    """Create categorization rules for testing auto-categorization."""
    rules = [
        ("salary", "contains", categories["Salary"], 10),
        ("supermercado", "contains", categories["Groceries"], 5),
        ("mercado", "contains", categories["Groceries"], 4),
        ("iberdrola", "contains", categories["Utilities"], 5),
        ("luz", "contains", categories["Utilities"], 4),
        ("restaurante", "contains", categories["Dining Out"], 5),
        ("alquiler", "contains", categories["Rent"], 5),
    ]
    for pattern, match_type, category_id, priority in rules:
        resp = await client.post(
            "/api/categories/rules",
            json={
                "pattern": pattern,
                "match_type": match_type,
                "category_id": str(category_id),
                "priority": priority,
            },
            cookies={"session": cookie},
        )
        assert resp.status_code == 201


class TestCSVImportParsing:
    """Test parsing of various bank CSV formats."""

    @pytest.mark.asyncio
    async def test_ing_direct_format(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test ING Direct format: comma-separated, dot decimal, date first."""
        cookie = await _login_user(async_client, in_memory_mailer, "ing@test.com")
        account_id = await _create_account(async_client, cookie)
        categories = await _create_categories(async_client, cookie)
        await _create_rules(async_client, cookie, categories)

        content = _read_fixture("ing_direct.csv")
        mapping = json.dumps(
            {
                "date": "Fecha",
                "description": "Concepto",
                "amount": "Importe",
            }
        )

        resp = await async_client.post(
            "/api/imports",
            files={"file": ("ing.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])

        # Run worker
        await _run_import_worker(job_id)

        # Verify results
        resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        assert resp.status_code == 200
        job = resp.json()
        assert job["status"] == "done"
        assert job["inserted"] == 5
        assert job["duplicates"] == 0
        assert job["errors"] == {}

    @pytest.mark.asyncio
    async def test_bbva_format(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test BBVA format: semicolon-separated, comma decimal, dd/mm/yyyy."""
        cookie = await _login_user(async_client, in_memory_mailer, "bbva@test.com")
        account_id = await _create_account(async_client, cookie)
        categories = await _create_categories(async_client, cookie)
        await _create_rules(async_client, cookie, categories)

        content = _read_fixture("bbva.csv")
        mapping = json.dumps(
            {
                "date": "Fecha",
                "description": "Concepto",
                "amount": None,  # Uses debit/credit columns
            }
        )

        resp = await async_client.post(
            "/api/imports",
            files={"file": ("bbva.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])

        await _run_import_worker(job_id)

        resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        assert resp.status_code == 200
        job = resp.json()
        assert job["status"] == "done"
        assert job["inserted"] == 5
        assert job["duplicates"] == 0

    @pytest.mark.asyncio
    async def test_santander_format(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test Santander format: tab-separated, comma decimal, with Tipo column."""
        cookie = await _login_user(async_client, in_memory_mailer, "santander@test.com")
        account_id = await _create_account(async_client, cookie)
        categories = await _create_categories(async_client, cookie)
        await _create_rules(async_client, cookie, categories)

        content = _read_fixture("santander.csv")
        mapping = json.dumps(
            {
                "date": "Fecha",
                "description": "Descripción",
                "amount": "Importe",
                "category": None,
            }
        )

        resp = await async_client.post(
            "/api/imports",
            files={"file": ("santander.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])

        await _run_import_worker(job_id)

        resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        assert resp.status_code == 200
        job = resp.json()
        assert job["status"] == "done"
        assert job["inserted"] == 5

    @pytest.mark.asyncio
    async def test_debit_credit_format(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Test US-style format with separate Debit/Credit columns."""
        cookie = await _login_user(async_client, in_memory_mailer, "debitcredit@test.com")
        account_id = await _create_account(async_client, cookie, currency="USD")
        categories = await _create_categories(async_client, cookie)
        await _create_rules(async_client, cookie, categories)

        content = _read_fixture("debit_credit.csv")
        mapping = json.dumps(
            {
                "date": "Date",
                "description": "Description",
                "debit": "Debit",
                "credit": "Credit",
                "category": None,
            }
        )

        resp = await async_client.post(
            "/api/imports",
            files={"file": ("debit_credit.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])

        await _run_import_worker(job_id)

        resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        assert resp.status_code == 200
        job = resp.json()
        assert job["status"] == "done"
        assert job["inserted"] == 5


class TestCSVImportIdempotency:
    """Test that re-importing the same file produces 0 inserted."""

    @pytest.mark.asyncio
    async def test_reimport_same_file_zero_inserted(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Re-importing identical CSV should insert 0 (all duplicates via import_hash)."""
        cookie = await _login_user(async_client, in_memory_mailer, "reimport@test.com")
        account_id = await _create_account(async_client, cookie)
        categories = await _create_categories(async_client, cookie)
        await _create_rules(async_client, cookie, categories)

        content = _read_fixture("ing_direct.csv")
        mapping = json.dumps(
            {
                "date": "Fecha",
                "description": "Concepto",
                "amount": "Importe",
            }
        )

        # First import
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("ing.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id_1 = UUID(resp.json()["import_id"])
        await _run_import_worker(job_id_1)

        resp = await async_client.get(f"/api/imports/{job_id_1}", cookies={"session": cookie})
        assert resp.json()["inserted"] == 5

        # Second import with SAME file
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("ing.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id_2 = UUID(resp.json()["import_id"])
        await _run_import_worker(job_id_2)

        resp = await async_client.get(f"/api/imports/{job_id_2}", cookies={"session": cookie})
        job = resp.json()
        assert job["status"] == "done"
        assert job["inserted"] == 0, "Re-import should insert 0 (all duplicates)"
        assert job["duplicates"] == 5, "All 5 should be duplicates"

    @pytest.mark.asyncio
    async def test_reimport_different_file_same_data_zero_inserted(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Re-importing different file with same data should also be deduped."""
        cookie = await _login_user(async_client, in_memory_mailer, "reimport2@test.com")
        account_id = await _create_account(async_client, cookie)
        categories = await _create_categories(async_client, cookie)
        await _create_rules(async_client, cookie, categories)

        content = _read_fixture("ing_direct.csv")
        mapping = json.dumps(
            {
                "date": "Fecha",
                "description": "Concepto",
                "amount": "Importe",
            }
        )

        # First import
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("ing.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        job_id_1 = UUID(resp.json()["import_id"])
        await _run_import_worker(job_id_1)

        # Second import with different filename but same content
        resp = await async_client.post(
            "/api/imports",
            files={"file": ("ing_different_name.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        job_id_2 = UUID(resp.json()["import_id"])
        await _run_import_worker(job_id_2)

        resp = await async_client.get(f"/api/imports/{job_id_2}", cookies={"session": cookie})
        job = resp.json()
        assert job["inserted"] == 0
        assert job["duplicates"] == 5


class TestCSVImportErrorHandling:
    """Test that error rows don't abort the entire file."""

    @pytest.mark.asyncio
    async def test_rows_with_errors_dont_abort(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """CSV with some invalid rows should process valid ones and record errors."""
        cookie = await _login_user(async_client, in_memory_mailer, "errors@test.com")
        account_id = await _create_account(async_client, cookie)
        categories = await _create_categories(async_client, cookie)
        await _create_rules(async_client, cookie, categories)

        content = _read_fixture("with_errors.csv")
        mapping = json.dumps(
            {
                "date": "Fecha",
                "description": "Concepto",
                "amount": "Importe",
            }
        )

        resp = await async_client.post(
            "/api/imports",
            files={"file": ("errors.csv", content, "text/csv")},
            data={"account_id": str(account_id), "mapping": mapping},
            cookies={"session": cookie},
        )
        assert resp.status_code == 202
        job_id = UUID(resp.json()["import_id"])

        await _run_import_worker(job_id)

        resp = await async_client.get(f"/api/imports/{job_id}", cookies={"session": cookie})
        job = resp.json()
        assert job["status"] == "done"
        # Valid rows: row 1, 2, 5, 7 = 4 valid
        assert job["inserted"] == 4
        # Error rows: row 3 (missing date), row 4 (missing amount), row 6 (invalid date) = 3 errors
        assert len(job["errors"]) == 3
        assert "row_3" in job["errors"]
        assert "row_4" in job["errors"]
        assert "row_6" in job["errors"]
        # Check error messages are descriptive
        assert "date" in job["errors"]["row_3"].lower() or "fecha" in job["errors"]["row_3"].lower()
        assert "amount" in job["errors"]["row_4"].lower() or "importe" in job["errors"]["row_4"].lower()
        assert "date" in job["errors"]["row_6"].lower() or "fecha" in job["errors"]["row_6"].lower()


class TestCSVImportPreview:
    """Test the preview endpoint."""

    @pytest.mark.asyncio
    async def test_preview_returns_headers_and_rows(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
    ) -> None:
        """Preview should return headers, first 20 rows, and suggested mapping."""
        cookie = await _login_user(async_client, in_memory_mailer, "preview@test.com")

        content = _read_fixture("ing_direct.csv")

        resp = await async_client.post(
            "/api/imports/preview",
            files={"file": ("ing.csv", content, "text/csv")},
            cookies={"session": cookie},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "headers" in data
        assert "rows" in data
        assert "suggested_mapping" in data
        assert data["headers"] == ["Fecha", "Concepto", "Importe", "Saldo"]
        assert len(data["rows"]) == 5  # All 5 data rows
        # Should suggest mapping based on header names
        assert "date" in data["suggested_mapping"]
        assert "description" in data["suggested_mapping"]
        assert "amount" in data["suggested_mapping"]


async def _run_import_worker(job_id: UUID) -> None:
    """Run the arq worker to process the import job."""
    from finance.worker.settings import get_redis_settings

    redis = await create_pool(get_redis_settings())

    # Actually run the worker function directly (no need to poll arq result)
    from finance.worker.jobs import process_csv_import

    class MockCtx:
        pass

    await process_csv_import(MockCtx(), str(job_id))
    await redis.close()