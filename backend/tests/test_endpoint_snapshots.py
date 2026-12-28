"""Characterization snapshot tests for every HTTP endpoint and error envelope.

Snapshots capture the exact JSON shape and static values returned by every
endpoint (success) and every error envelope code registered in
``finance.core.errors``. Dynamic identifiers, timestamps, latencies, cursors,
and generated upload paths are normalized to deterministic placeholders so
snapshots remain stable across runs and environments.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from syrupy.assertion import SnapshotAssertion
from syrupy.extensions.json import JSONSnapshotExtension

from finance.core.config import clear_settings_cache
from finance.core.errors import Forbidden, InternalError
from finance.core.mail import InMemoryMailer
from finance.core.sessions import SessionManager
from finance.modules.auth.models import User

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)
_ISO_DT_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$")
_IMPORT_PATH_RE = re.compile(r".*[\\/][0-9a-f]{32}\.csv$")

_EXCLUDED_ROUTES = {
    ("GET", "/api/docs"),
    ("GET", "/api/redoc"),
    ("GET", "/api/openapi.json"),
    ("GET", "/docs/oauth2-redirect"),
    ("GET", "/openapi.json"),
    ("GET", "/docs"),
    ("GET", "/redoc"),
}

_COVERED_HTTP_ROUTES = {
    ("GET", "/api/health"),
    ("GET", "/api/health/live"),
    ("GET", "/api/health/ready"),
    ("POST", "/api/auth/magic-link"),
    ("POST", "/api/auth/verify"),
    ("GET", "/api/auth/me"),
    ("POST", "/api/auth/logout"),
    ("POST", "/api/auth/logout-all"),
    ("POST", "/api/accounts"),
    ("GET", "/api/accounts"),
    ("GET", "/api/accounts/{account_id}"),
    ("PATCH", "/api/accounts/{account_id}"),
    ("PATCH", "/api/accounts/{account_id}/archive"),
    ("DELETE", "/api/accounts/{account_id}"),
    ("POST", "/api/transactions"),
    ("POST", "/api/transactions/transfer"),
    ("GET", "/api/transactions"),
    ("GET", "/api/transactions/{txn_id}"),
    ("PATCH", "/api/transactions/{txn_id}"),
    ("DELETE", "/api/transactions/{txn_id}"),
    ("POST", "/api/transfers"),
    ("GET", "/api/transfers"),
    ("GET", "/api/transfers/{transfer_id}"),
    ("PATCH", "/api/transfers/{transfer_id}"),
    ("DELETE", "/api/transfers/{transfer_id}"),
    ("POST", "/api/categories"),
    ("GET", "/api/categories"),
    ("GET", "/api/categories/{category_id}"),
    ("PATCH", "/api/categories/{category_id}"),
    ("DELETE", "/api/categories/{category_id}"),
    ("POST", "/api/categories/rules"),
    ("GET", "/api/categories/rules"),
    ("GET", "/api/categories/rules/{rule_id}"),
    ("PATCH", "/api/categories/rules/{rule_id}"),
    ("DELETE", "/api/categories/rules/{rule_id}"),
    ("POST", "/api/categories/rules/apply"),
    ("POST", "/api/budgets"),
    ("GET", "/api/budgets"),
    ("GET", "/api/budgets/{budget_id}"),
    ("PATCH", "/api/budgets/{budget_id}"),
    ("DELETE", "/api/budgets/{budget_id}"),
    ("POST", "/api/imports/preview"),
    ("POST", "/api/imports"),
    ("GET", "/api/imports"),
    ("GET", "/api/imports/{job_id}"),
    ("GET", "/api/reports/spending"),
    ("GET", "/api/reports/cashflow"),
}


def _normalize_string(value: str, key: str | None) -> str:
    """Replace dynamic string values with deterministic placeholders."""
    if _UUID_RE.match(value):
        return "<UUID>"
    if _ISO_DT_RE.match(value):
        return "<ISO_DATETIME>"
    if key == "file_path" and _IMPORT_PATH_RE.match(value):
        return "<IMPORT_FILE_PATH>"
    if key == "next_cursor":
        return "<CURSOR>"
    return value


def _normalize(value: Any, *, key: str | None = None) -> Any:
    """Replace dynamic values with deterministic placeholders."""
    if isinstance(value, dict):
        return {k: _normalize(v, key=k) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(item, key=key) for item in value]
    if isinstance(value, str):
        return _normalize_string(value, key)
    if key == "latency_ms" and isinstance(value, (int, float)):
        return "<LATENCY_MS>"
    if key == "timestamp" and isinstance(value, (int, float)):
        return "<TIMESTAMP>"
    return value


def _snapshot_payload(status_code: int, body: Any) -> dict[str, Any]:
    """Build canonical snapshot envelope containing HTTP status and normalized JSON."""
    return {"status": status_code, "body": _normalize(body)}


def _unique_email(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}@example.com"


def _extract_magic_token(mailer: InMemoryMailer, email: str) -> str:
    emails = mailer.get_emails_for(email)
    assert emails, f"Expected magic link email for {email}"
    content = emails[0].text or emails[0].html or ""
    match = re.search(r"token=([^&\s]+)", content)
    assert match, f"Token not found in email body: {content[:200]}"
    return match.group(1)


@pytest.fixture
def snapshot_json(snapshot: SnapshotAssertion) -> SnapshotAssertion:
    """Configure syrupy to store exact readable JSON files."""
    return snapshot.use_extension(JSONSnapshotExtension)


@pytest.fixture
async def snap_auth_client(
    test_app: FastAPI,
    session_factory: async_sessionmaker[AsyncSession],
    session_manager: SessionManager,
) -> AsyncGenerator[Callable[[str], Awaitable[AsyncClient]], None]:
    """Create authenticated clients bound to the test's session_factory and Redis session."""
    clients: list[AsyncClient] = []

    async def _make(prefix: str) -> AsyncClient:
        email = _unique_email(prefix)
        async with session_factory() as session:
            user = User(
                email=email,
                display_name=prefix,
                base_currency="EUR",
                timezone="Europe/Madrid",
            )
            session.add(user)
            await session.commit()
            user_id = user.id

        session_id = await session_manager.create_session(user_id)
        transport = ASGITransport(app=test_app)
        client = AsyncClient(transport=transport, base_url="http://test")
        client.cookies.set("session", session_id)
        clients.append(client)
        return client

    yield _make

    for client in clients:
        await client.aclose()


def test_all_http_routes_are_covered(test_app: FastAPI) -> None:
    """Fail if a new HTTP route is added without a characterization snapshot."""
    http_methods = {"get", "post", "put", "patch", "delete"}
    registered: set[tuple[str, str]] = set()
    for path, path_item in test_app.openapi()["paths"].items():
        for method in path_item:
            if method.lower() in http_methods:
                pair = (method.upper(), path)
                if pair not in _EXCLUDED_ROUTES:
                    registered.add(pair)

    missing = sorted(registered - _COVERED_HTTP_ROUTES)
    extra = sorted(_COVERED_HTTP_ROUTES - registered)
    assert not missing, f"HTTP routes missing snapshot coverage: {missing}"
    assert not extra, f"Covered routes no longer registered: {extra}"


class TestHealthAndAuthSnapshots:
    """Snapshots for /api/health and /api/auth/*."""

    async def test_health_ok(
        self, async_client: AsyncClient, snapshot_json: SnapshotAssertion
    ) -> None:
        resp = await async_client.get("/api/health")
        assert resp.status_code == 200
        assert _snapshot_payload(resp.status_code, resp.json()) == snapshot_json

    async def test_health_live_ok(
        self, async_client: AsyncClient, snapshot_json: SnapshotAssertion
    ) -> None:
        resp = await async_client.get("/api/health/live")
        assert resp.status_code == 200
        assert _snapshot_payload(resp.status_code, resp.json()) == snapshot_json

    async def test_health_ready_ok(
        self,
        async_client: AsyncClient,
        session_manager: SessionManager,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        from finance.core.health import WORKER_HEARTBEAT_KEY

        await session_manager.redis.set(WORKER_HEARTBEAT_KEY, "2026-01-01T00:00:00+00:00", ex=90)
        try:
            resp = await async_client.get("/api/health/ready")
            assert resp.status_code == 200
            assert _snapshot_payload(resp.status_code, resp.json()) == snapshot_json
        finally:
            await session_manager.redis.delete(WORKER_HEARTBEAT_KEY)

    async def test_auth_lifecycle(
        self,
        async_client: AsyncClient,
        in_memory_mailer: InMemoryMailer,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        email = _unique_email("snap-auth")
        ip_header = {"X-Forwarded-For": f"10.1.0.{uuid.uuid4().int % 250}"}
        in_memory_mailer.clear()

        magic_resp = await async_client.post(
            "/api/auth/magic-link", json={"email": email}, headers=ip_header
        )
        assert magic_resp.status_code == 202
        token = _extract_magic_token(in_memory_mailer, email)

        verify_resp = await async_client.post("/api/auth/verify", json={"token": token})
        assert verify_resp.status_code == 200
        cookie = verify_resp.cookies["session"]

        me_resp = await async_client.get("/api/auth/me", cookies={"session": cookie})
        assert me_resp.status_code == 200
        me_body = me_resp.json()
        me_body["email"] = "<EMAIL>"
        me_body["display_name"] = "<DISPLAY_NAME>"

        logout_resp = await async_client.post("/api/auth/logout", cookies={"session": cookie})
        assert logout_resp.status_code == 200

        # Log in again to snapshot logout-all
        in_memory_mailer.clear()
        await async_client.post("/api/auth/magic-link", json={"email": email}, headers=ip_header)
        token2 = _extract_magic_token(in_memory_mailer, email)
        verify_resp2 = await async_client.post("/api/auth/verify", json={"token": token2})
        cookie2 = verify_resp2.cookies["session"]

        logout_all_resp = await async_client.post(
            "/api/auth/logout-all", cookies={"session": cookie2}
        )
        assert logout_all_resp.status_code == 200

        assert {
            "magic_link": _snapshot_payload(magic_resp.status_code, magic_resp.json()),
            "verify": _snapshot_payload(verify_resp.status_code, verify_resp.json()),
            "me": _snapshot_payload(me_resp.status_code, me_body),
            "logout": _snapshot_payload(logout_resp.status_code, logout_resp.json()),
            "logout_all": _snapshot_payload(logout_all_resp.status_code, logout_all_resp.json()),
        } == snapshot_json


class TestAccountsSnapshots:
    """Snapshots for /api/accounts/*."""

    async def test_accounts_crud(
        self, snap_auth_client: Any, snapshot_json: SnapshotAssertion
    ) -> None:
        client = await snap_auth_client("snap-accounts")

        create_resp = await client.post(
            "/api/accounts",
            json={
                "name": "Checking",
                "type": "checking",
                "currency": "EUR",
                "opening_balance_minor": 100000,
            },
        )
        assert create_resp.status_code == 201
        account_id = create_resp.json()["id"]

        list_resp = await client.get("/api/accounts")
        assert list_resp.status_code == 200

        get_resp = await client.get(f"/api/accounts/{account_id}")
        assert get_resp.status_code == 200

        patch_resp = await client.patch(
            f"/api/accounts/{account_id}",
            json={"name": "Main Checking", "opening_balance_minor": 120000},
        )
        assert patch_resp.status_code == 200

        archive_resp = await client.patch(f"/api/accounts/{account_id}/archive")
        assert archive_resp.status_code == 204
        assert archive_resp.content == b""

        delete_resp = await client.delete(f"/api/accounts/{account_id}")
        assert delete_resp.status_code == 204
        assert delete_resp.content == b""

        await client.aclose()

        assert {
            "create": _snapshot_payload(create_resp.status_code, create_resp.json()),
            "list": _snapshot_payload(list_resp.status_code, list_resp.json()),
            "get": _snapshot_payload(get_resp.status_code, get_resp.json()),
            "update": _snapshot_payload(patch_resp.status_code, patch_resp.json()),
            "archive_status": archive_resp.status_code,
            "delete_status": delete_resp.status_code,
        } == snapshot_json


class TestTransactionsAndTransfersSnapshots:
    """Snapshots for /api/transactions/* and /api/transfers/*."""

    async def test_transactions_crud_and_legacy_transfer(
        self, snap_auth_client: Any, snapshot_json: SnapshotAssertion
    ) -> None:
        client = await snap_auth_client("snap-txns")

        acc_a = (
            await client.post(
                "/api/accounts",
                json={"name": "Checking", "type": "checking", "currency": "EUR"},
            )
        ).json()["id"]
        acc_b = (
            await client.post(
                "/api/accounts",
                json={"name": "Savings", "type": "savings", "currency": "EUR"},
            )
        ).json()["id"]
        cat_id = (
            await client.post("/api/categories", json={"name": "Groceries", "kind": "expense"})
        ).json()["id"]

        create_resp = await client.post(
            "/api/transactions",
            json={
                "account_id": acc_a,
                "booked_on": "2025-01-15",
                "amount_minor": -4599,
                "description": "Supermarket",
                "category_id": cat_id,
                "notes": "Weekly shop",
            },
        )
        assert create_resp.status_code == 201
        txn_id = create_resp.json()["id"]

        get_resp = await client.get(f"/api/transactions/{txn_id}")
        assert get_resp.status_code == 200

        list_resp = await client.get("/api/transactions")
        assert list_resp.status_code == 200

        patch_resp = await client.patch(
            f"/api/transactions/{txn_id}",
            json={"amount_minor": -4999, "notes": "Updated shop"},
        )
        assert patch_resp.status_code == 200

        legacy_transfer_resp = await client.post(
            "/api/transactions/transfer",
            json={
                "from_account_id": acc_a,
                "to_account_id": acc_b,
                "booked_on": "2025-01-20",
                "from_amount_minor": -25000,
                "to_amount_minor": 25000,
                "description": "Monthly savings",
            },
        )
        assert legacy_transfer_resp.status_code == 201

        delete_resp = await client.delete(f"/api/transactions/{txn_id}")
        assert delete_resp.status_code == 204
        assert delete_resp.content == b""

        await client.aclose()

        assert {
            "create": _snapshot_payload(create_resp.status_code, create_resp.json()),
            "get": _snapshot_payload(get_resp.status_code, get_resp.json()),
            "list": _snapshot_payload(list_resp.status_code, list_resp.json()),
            "update": _snapshot_payload(patch_resp.status_code, patch_resp.json()),
            "legacy_transfer": _snapshot_payload(
                legacy_transfer_resp.status_code, legacy_transfer_resp.json()
            ),
            "delete_status": delete_resp.status_code,
        } == snapshot_json

    async def test_transfers_crud(
        self, snap_auth_client: Any, snapshot_json: SnapshotAssertion
    ) -> None:
        client = await snap_auth_client("snap-transfers")

        acc_a = (
            await client.post(
                "/api/accounts",
                json={"name": "Checking", "type": "checking", "currency": "EUR"},
            )
        ).json()["id"]
        acc_b = (
            await client.post(
                "/api/accounts",
                json={"name": "Savings", "type": "savings", "currency": "EUR"},
            )
        ).json()["id"]

        create_resp = await client.post(
            "/api/transfers",
            json={
                "from_account_id": acc_a,
                "to_account_id": acc_b,
                "booked_on": "2025-01-25",
                "from_amount_minor": -50000,
                "to_amount_minor": 50000,
                "description": "Reserve transfer",
                "notes": "Emergency fund",
            },
        )
        assert create_resp.status_code == 201
        transfer_id = create_resp.json()["transfer_id"]

        list_resp = await client.get("/api/transfers")
        assert list_resp.status_code == 200

        get_resp = await client.get(f"/api/transfers/{transfer_id}")
        assert get_resp.status_code == 200

        patch_resp = await client.patch(
            f"/api/transfers/{transfer_id}",
            json={"description": "Updated reserve transfer", "notes": "Updated note"},
        )
        assert patch_resp.status_code == 200

        delete_resp = await client.delete(f"/api/transfers/{transfer_id}")
        assert delete_resp.status_code == 204
        assert delete_resp.content == b""

        await client.aclose()

        assert {
            "create": _snapshot_payload(create_resp.status_code, create_resp.json()),
            "list": _snapshot_payload(list_resp.status_code, list_resp.json()),
            "get": _snapshot_payload(get_resp.status_code, get_resp.json()),
            "update": _snapshot_payload(patch_resp.status_code, patch_resp.json()),
            "delete_status": delete_resp.status_code,
        } == snapshot_json


class TestCategoriesAndRulesSnapshots:
    """Snapshots for /api/categories/* and /api/categories/rules/*."""

    async def test_categories_crud_and_tree(
        self, snap_auth_client: Any, snapshot_json: SnapshotAssertion
    ) -> None:
        client = await snap_auth_client("snap-categories")

        parent_resp = await client.post("/api/categories", json={"name": "Food", "kind": "expense"})
        assert parent_resp.status_code == 201
        parent_id = parent_resp.json()["id"]

        child_resp = await client.post(
            "/api/categories",
            json={"name": "Groceries", "kind": "expense", "parent_id": parent_id},
        )
        assert child_resp.status_code == 201
        child_id = child_resp.json()["id"]

        list_resp = await client.get("/api/categories")
        assert list_resp.status_code == 200

        get_resp = await client.get(f"/api/categories/{parent_id}")
        assert get_resp.status_code == 200

        patch_resp = await client.patch(
            f"/api/categories/{child_id}", json={"name": "Supermarkets"}
        )
        assert patch_resp.status_code == 200

        delete_resp = await client.delete(f"/api/categories/{child_id}")
        assert delete_resp.status_code == 204
        assert delete_resp.content == b""

        await client.aclose()

        assert {
            "create_parent": _snapshot_payload(parent_resp.status_code, parent_resp.json()),
            "create_child": _snapshot_payload(child_resp.status_code, child_resp.json()),
            "list_tree": _snapshot_payload(list_resp.status_code, list_resp.json()),
            "get": _snapshot_payload(get_resp.status_code, get_resp.json()),
            "update": _snapshot_payload(patch_resp.status_code, patch_resp.json()),
            "delete_status": delete_resp.status_code,
        } == snapshot_json

    async def test_category_rules_crud_and_apply(
        self, snap_auth_client: Any, snapshot_json: SnapshotAssertion
    ) -> None:
        client = await snap_auth_client("snap-rules")

        acc_id = (
            await client.post(
                "/api/accounts",
                json={"name": "Checking", "type": "checking", "currency": "EUR"},
            )
        ).json()["id"]
        cat_id = (
            await client.post("/api/categories", json={"name": "Transport", "kind": "expense"})
        ).json()["id"]
        await client.post(
            "/api/transactions",
            json={
                "account_id": acc_id,
                "booked_on": "2025-01-10",
                "amount_minor": -1500,
                "description": "Metro ticket",
            },
        )

        create_resp = await client.post(
            "/api/categories/rules",
            json={
                "pattern": "metro",
                "match_type": "contains",
                "category_id": cat_id,
                "priority": 10,
            },
        )
        assert create_resp.status_code == 201
        rule_id = create_resp.json()["id"]

        list_resp = await client.get("/api/categories/rules")
        assert list_resp.status_code == 200

        get_resp = await client.get(f"/api/categories/rules/{rule_id}")
        assert get_resp.status_code == 200

        patch_resp = await client.patch(f"/api/categories/rules/{rule_id}", json={"priority": 20})
        assert patch_resp.status_code == 200

        apply_resp = await client.post("/api/categories/rules/apply")
        assert apply_resp.status_code == 200

        delete_resp = await client.delete(f"/api/categories/rules/{rule_id}")
        assert delete_resp.status_code == 204
        assert delete_resp.content == b""

        await client.aclose()

        assert {
            "create": _snapshot_payload(create_resp.status_code, create_resp.json()),
            "list": _snapshot_payload(list_resp.status_code, list_resp.json()),
            "get": _snapshot_payload(get_resp.status_code, get_resp.json()),
            "update": _snapshot_payload(patch_resp.status_code, patch_resp.json()),
            "apply": _snapshot_payload(apply_resp.status_code, apply_resp.json()),
            "delete_status": delete_resp.status_code,
        } == snapshot_json


class TestBudgetsImportsAndReportsSnapshots:
    """Snapshots for /api/budgets/*, /api/imports/*, and /api/reports/*."""

    async def test_budgets_crud(
        self, snap_auth_client: Any, snapshot_json: SnapshotAssertion
    ) -> None:
        client = await snap_auth_client("snap-budgets")

        acc_id = (
            await client.post(
                "/api/accounts",
                json={"name": "Checking", "type": "checking", "currency": "EUR"},
            )
        ).json()["id"]
        cat_id = (
            await client.post("/api/categories", json={"name": "Dining", "kind": "expense"})
        ).json()["id"]

        create_resp = await client.post(
            "/api/budgets",
            json={"category_id": cat_id, "month": "2025-01", "limit_minor": 30000},
        )
        assert create_resp.status_code == 201
        budget_id = create_resp.json()["id"]

        await client.post(
            "/api/transactions",
            json={
                "account_id": acc_id,
                "booked_on": "2025-01-12",
                "amount_minor": -7500,
                "description": "Dinner",
                "category_id": cat_id,
            },
        )

        list_resp = await client.get("/api/budgets", params={"month": "2025-01"})
        assert list_resp.status_code == 200

        get_resp = await client.get(f"/api/budgets/{budget_id}")
        assert get_resp.status_code == 200

        patch_resp = await client.patch(f"/api/budgets/{budget_id}", json={"limit_minor": 35000})
        assert patch_resp.status_code == 200

        delete_resp = await client.delete(f"/api/budgets/{budget_id}")
        assert delete_resp.status_code == 204
        assert delete_resp.content == b""

        await client.aclose()

        assert {
            "create": _snapshot_payload(create_resp.status_code, create_resp.json()),
            "list": _snapshot_payload(list_resp.status_code, list_resp.json()),
            "get": _snapshot_payload(get_resp.status_code, get_resp.json()),
            "update": _snapshot_payload(patch_resp.status_code, patch_resp.json()),
            "delete_status": delete_resp.status_code,
        } == snapshot_json

    async def test_imports_preview_create_list_get(
        self,
        snap_auth_client: Any,
        tmp_path: Any,
        monkeypatch: pytest.MonkeyPatch,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        monkeypatch.setenv("IMPORT_UPLOAD_DIR", str(tmp_path))
        clear_settings_cache()

        client = await snap_auth_client("snap-imports")
        acc_id = (
            await client.post(
                "/api/accounts",
                json={"name": "Checking", "type": "checking", "currency": "EUR"},
            )
        ).json()["id"]

        csv_bytes = b"Date,Description,Amount\n2025-01-02,Coffee,-3.50\n2025-01-03,Salary,2500.00\n"

        preview_resp = await client.post(
            "/api/imports/preview",
            files={"file": ("statement.csv", csv_bytes, "text/csv")},
        )
        assert preview_resp.status_code == 200

        fake_pool = AsyncMock()
        fake_pool.enqueue_job = AsyncMock(return_value=None)
        fake_pool.close = AsyncMock(return_value=None)
        with patch("finance.modules.imports.router.create_pool", return_value=fake_pool):
            create_resp = await client.post(
                "/api/imports",
                files={"file": ("statement.csv", csv_bytes, "text/csv")},
                data={
                    "account_id": acc_id,
                    "mapping": '{"date":"Date","description":"Description","amount":"Amount"}',
                },
            )
        assert create_resp.status_code == 202
        job_id = create_resp.json()["import_id"]

        list_resp = await client.get("/api/imports")
        assert list_resp.status_code == 200

        get_resp = await client.get(f"/api/imports/{job_id}")
        assert get_resp.status_code == 200

        await client.aclose()

        assert {
            "preview": _snapshot_payload(preview_resp.status_code, preview_resp.json()),
            "create": _snapshot_payload(create_resp.status_code, create_resp.json()),
            "list": _snapshot_payload(list_resp.status_code, list_resp.json()),
            "get": _snapshot_payload(get_resp.status_code, get_resp.json()),
        } == snapshot_json

    async def test_reports_spending_and_cashflow(
        self, snap_auth_client: Any, snapshot_json: SnapshotAssertion
    ) -> None:
        client = await snap_auth_client("snap-reports")

        acc_id = (
            await client.post(
                "/api/accounts",
                json={"name": "Checking", "type": "checking", "currency": "EUR"},
            )
        ).json()["id"]
        expense_cat_id = (
            await client.post("/api/categories", json={"name": "Groceries", "kind": "expense"})
        ).json()["id"]
        income_cat_id = (
            await client.post("/api/categories", json={"name": "Salary", "kind": "income"})
        ).json()["id"]

        await client.post(
            "/api/transactions",
            json={
                "account_id": acc_id,
                "booked_on": "2025-01-10",
                "amount_minor": 300000,
                "description": "January Salary",
                "category_id": income_cat_id,
            },
        )
        await client.post(
            "/api/transactions",
            json={
                "account_id": acc_id,
                "booked_on": "2025-01-15",
                "amount_minor": -12500,
                "description": "Grocery run",
                "category_id": expense_cat_id,
            },
        )
        await client.post(
            "/api/transactions",
            json={
                "account_id": acc_id,
                "booked_on": "2025-02-05",
                "amount_minor": -8000,
                "description": "Market",
                "category_id": expense_cat_id,
            },
        )

        by_cat_resp = await client.get(
            "/api/reports/spending",
            params={
                "from": "2025-01-01",
                "to": "2025-02-28",
                "group_by": "category",
                "currency": "EUR",
            },
        )
        assert by_cat_resp.status_code == 200

        by_month_resp = await client.get(
            "/api/reports/spending",
            params={
                "from": "2025-01-01",
                "to": "2025-02-28",
                "group_by": "month",
                "currency": "EUR",
            },
        )
        assert by_month_resp.status_code == 200

        cashflow_resp = await client.get(
            "/api/reports/cashflow",
            params={"months": 2, "currency": "EUR", "reference_date": "2025-02-15"},
        )
        assert cashflow_resp.status_code == 200

        await client.aclose()

        assert {
            "spending_by_category": _snapshot_payload(by_cat_resp.status_code, by_cat_resp.json()),
            "spending_by_month": _snapshot_payload(by_month_resp.status_code, by_month_resp.json()),
            "cashflow": _snapshot_payload(cashflow_resp.status_code, cashflow_resp.json()),
        } == snapshot_json


class TestErrorEnvelopeSnapshots:
    """Snapshots for every error envelope code registered in finance.core.errors."""

    async def test_api_endpoint_errors(
        self,
        async_client: AsyncClient,
        snap_auth_client: Any,
        monkeypatch: pytest.MonkeyPatch,
        snapshot_json: SnapshotAssertion,
    ) -> None:
        # 401 UNAUTHORIZED (missing cookie)
        unauth_resp = await async_client.get("/api/auth/me")
        assert unauth_resp.status_code == 401

        # 401 UNAUTHORIZED (invalid magic link token)
        invalid_token_resp = await async_client.post(
            "/api/auth/verify", json={"token": "invalid-token"}
        )
        assert invalid_token_resp.status_code == 401

        client = await snap_auth_client("snap-errors")

        # 404 NOT_FOUND
        not_found_resp = await client.get(f"/api/accounts/{uuid.uuid4()}")
        assert not_found_resp.status_code == 404

        # 409 CONFLICT (current archive_account behavior when account has transactions)
        acc_id = (
            await client.post(
                "/api/accounts",
                json={"name": "Checking", "type": "checking", "currency": "EUR"},
            )
        ).json()["id"]
        await client.post(
            "/api/transactions",
            json={
                "account_id": acc_id,
                "booked_on": "2025-01-05",
                "amount_minor": -100,
                "description": "Fee",
            },
        )
        conflict_resp = await client.patch(f"/api/accounts/{acc_id}/archive")
        assert conflict_resp.status_code == 409

        # 422 VALIDATION_ERROR (RequestValidationError with extra="forbid")
        req_val_resp = await client.post(
            "/api/accounts",
            json={
                "name": "Bad",
                "type": "invalid",
                "currency": "EUR",
                "unexpected": True,
            },
        )
        assert req_val_resp.status_code == 422

        # 422 VALIDATION_ERROR (AppValidationError)
        app_val_resp = await client.post(
            "/api/imports/preview",
            files={"file": ("empty.csv", b"", "text/csv")},
        )
        assert app_val_resp.status_code == 422

        await client.aclose()

        # 429 RATE_LIMITED
        monkeypatch.setenv("MAGIC_LINK_RATE_LIMIT_PER_EMAIL_PER_HOUR", "1")
        clear_settings_cache()
        rl_email = _unique_email("snap-ratelimit")
        rl_ip = {"X-Forwarded-For": f"10.2.0.{uuid.uuid4().int % 250}"}
        first = await async_client.post(
            "/api/auth/magic-link", json={"email": rl_email}, headers=rl_ip
        )
        assert first.status_code == 202
        rate_limited_resp = await async_client.post(
            "/api/auth/magic-link", json={"email": rl_email}, headers=rl_ip
        )
        assert rate_limited_resp.status_code == 429
        assert "retry-after" in rate_limited_resp.headers

        assert {
            "unauthorized_missing_session": _snapshot_payload(
                unauth_resp.status_code, unauth_resp.json()
            ),
            "unauthorized_invalid_token": _snapshot_payload(
                invalid_token_resp.status_code, invalid_token_resp.json()
            ),
            "not_found": _snapshot_payload(not_found_resp.status_code, not_found_resp.json()),
            "conflict": _snapshot_payload(conflict_resp.status_code, conflict_resp.json()),
            "validation_request": _snapshot_payload(req_val_resp.status_code, req_val_resp.json()),
            "validation_app": _snapshot_payload(app_val_resp.status_code, app_val_resp.json()),
            "rate_limited": _snapshot_payload(
                rate_limited_resp.status_code, rate_limited_resp.json()
            ),
        } == snapshot_json

    async def test_registered_error_handlers(
        self, test_app: FastAPI, snapshot_json: SnapshotAssertion
    ) -> None:
        """Snapshot error handlers not directly raised by current endpoints."""

        class _ProbeModel(BaseModel):
            amount: int

        @test_app.get("/_test/forbidden")
        async def _probe_forbidden() -> None:
            raise Forbidden("Access denied")

        @test_app.get("/_test/pydantic-validation")
        async def _probe_pydantic_validation() -> None:
            _ProbeModel.model_validate({"amount": "not-an-int"})

        @test_app.get("/_test/internal-error")
        async def _probe_internal_error() -> None:
            raise InternalError("Database unavailable")

        @test_app.get("/_test/unhandled-error")
        async def _probe_unhandled_error() -> None:
            raise RuntimeError("boom")

        transport = ASGITransport(app=test_app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            forbidden_resp = await client.get("/_test/forbidden")
            pydantic_val_resp = await client.get("/_test/pydantic-validation")
            internal_resp = await client.get("/_test/internal-error")
            unhandled_resp = await client.get("/_test/unhandled-error")

        assert forbidden_resp.status_code == 403
        assert pydantic_val_resp.status_code == 422
        assert internal_resp.status_code == 500
        assert unhandled_resp.status_code == 500

        assert {
            "forbidden": _snapshot_payload(forbidden_resp.status_code, forbidden_resp.json()),
            "pydantic_validation": _snapshot_payload(
                pydantic_val_resp.status_code, pydantic_val_resp.json()
            ),
            "internal_error": _snapshot_payload(internal_resp.status_code, internal_resp.json()),
            "unhandled_error": _snapshot_payload(unhandled_resp.status_code, unhandled_resp.json()),
        } == snapshot_json
