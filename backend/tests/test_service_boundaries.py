"""Tests verifying Protocol-based service boundaries and DI-only routers."""

from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from finance.core.errors import NotFound, ValidationError
from finance.modules.accounts.service import AccountRepositoryProtocol, AccountService
from finance.modules.auth.service import AuthRepositoryProtocol, AuthService
from finance.modules.budgets.service import BudgetRepositoryProtocol, BudgetService
from finance.modules.categories.service import CategoryRepositoryProtocol, CategoryService
from finance.modules.imports.service import ImportRepositoryProtocol, ImportService
from finance.modules.reports.service import ReportsRepositoryProtocol, ReportsService
from finance.modules.transactions.service import (
    TransactionRepositoryProtocol,
    TransactionService,
)
from finance.modules.transfers.service import TransferRepositoryProtocol, TransferService


def test_protocols_are_typing_protocols() -> None:
    for proto in (
        AccountRepositoryProtocol,
        AuthRepositoryProtocol,
        BudgetRepositoryProtocol,
        CategoryRepositoryProtocol,
        ImportRepositoryProtocol,
        ReportsRepositoryProtocol,
        TransactionRepositoryProtocol,
        TransferRepositoryProtocol,
    ):
        assert getattr(proto, "_is_protocol", False) is True


def test_routers_do_not_construct_repositories_or_services() -> None:
    modules_dir = Path(__file__).parent.parent / "src" / "finance" / "modules"
    router_files = sorted(modules_dir.glob("*/router.py"))
    assert router_files

    for router_file in router_files:
        content = router_file.read_text(encoding="utf-8")
        assert "Repository(" not in content, f"{router_file} manually constructs a repository"
        assert "Service(" not in content, f"{router_file} manually constructs a service"
        assert "def get_" not in content or "_service(" not in content.split("def get_", 1)[1], (
            f"{router_file} still defines a local get_*_service factory"
        )


async def test_services_run_with_fake_protocol_repositories() -> None:
    user_id = uuid4()
    account_id = uuid4()
    category_id = uuid4()
    now = datetime.now(UTC)

    fake_account = SimpleNamespace(
        id=account_id,
        user_id=user_id,
        name="Checking",
        type="checking",
        currency="EUR",
        opening_balance_minor=1000,
    )
    fake_category = SimpleNamespace(
        id=category_id,
        user_id=user_id,
        name="Food",
        kind="expense",
        parent_id=None,
    )

    class FakeAccountRepo:
        async def create(
            self,
            user_id: Any,
            name: str,
            type: str,
            currency: str,
            opening_balance_minor: int = 0,
        ) -> Any:
            return fake_account

        async def get_by_id(self, account_id: Any, user_id: Any) -> Any:
            return fake_account if account_id == fake_account.id else None

        async def get_by_id_with_balance(self, account_id: Any, user_id: Any) -> Any:
            return (fake_account, 1000) if account_id == fake_account.id else None

        async def list_by_user_with_balances_paginated(
            self,
            user_id: Any,
            include_archived: bool = False,
            cursor: str | None = None,
            limit: int = 50,
        ) -> tuple[list[tuple[Any, int]], str | None]:
            return [(fake_account, 1000)], None

        async def update(self, *args: Any, **kwargs: Any) -> Any:
            return fake_account

        async def has_transactions(self, account_id: Any, user_id: Any) -> bool:
            return False

        async def archive(self, account_id: Any, user_id: Any) -> bool:
            return True

        async def delete(self, account_id: Any, user_id: Any) -> bool:
            return True

    class FakeCategoryLookup:
        async def get_by_id(self, category_id: Any, user_id: Any) -> Any:
            return fake_category if category_id == fake_category.id else None

    class FakeBudgetRepo:
        async def create(
            self, user_id: Any, category_id: Any, month: date, limit_minor: int
        ) -> Any:
            return SimpleNamespace(
                id=uuid4(),
                user_id=user_id,
                category_id=category_id,
                month=month,
                limit_minor=limit_minor,
            )

        async def get_by_id(self, budget_id: Any, user_id: Any) -> Any:
            return None

        async def update(self, budget_id: Any, user_id: Any, limit_minor: int) -> Any:
            return None

        async def delete(self, budget_id: Any, user_id: Any) -> bool:
            return False

        async def get_budget_with_spending(
            self, user_id: Any, month: date, user_tz: str = "UTC"
        ) -> list[dict[str, Any]]:
            return []

    class FakeReportsRepo:
        async def get_spending_report(
            self,
            user_id: Any,
            from_date: date,
            to_date: date,
            group_by: str,
            currency: str | None = None,
            user_tz: str = "UTC",
        ) -> list[dict[str, Any]]:
            return [
                {
                    "group": "Food (EUR)",
                    "amount_minor": 500,
                    "count": 1,
                    "currency": "EUR",
                }
            ]

        async def get_cashflow_report(
            self,
            user_id: Any,
            months: int,
            currency: str | None = None,
            reference_date: date | None = None,
            user_tz: str = "UTC",
        ) -> list[dict[str, Any]]:
            return []

    class FakeImportRepo:
        session: Any = SimpleNamespace(info={})

        async def create(
            self, user_id: Any, account_id: Any, file_path: str, mapping: dict[str, Any]
        ) -> Any:
            return SimpleNamespace(
                id=uuid4(),
                user_id=user_id,
                account_id=account_id,
                file_path=file_path,
                mapping=mapping,
                status="pending",
                created_at=now,
                updated_at=now,
            )

        async def get_by_id(self, job_id: Any, user_id: Any) -> Any:
            return None

        async def list_by_user(self, user_id: Any, status: str | None = None) -> list[Any]:
            return []

    account_service = AccountService(FakeAccountRepo())
    acc, balance = await account_service.get_account(account_id, user_id)
    assert acc.id == account_id
    assert balance == 1000

    budget_service = BudgetService(FakeBudgetRepo(), FakeCategoryLookup())
    budget = await budget_service.create_budget(user_id, category_id, date(2025, 1, 1), 5000)
    assert budget.limit_minor == 5000

    with pytest.raises(NotFound):
        await budget_service.create_budget(user_id, uuid4(), date(2025, 1, 1), 5000)

    reports_service = ReportsService(FakeReportsRepo())
    spending = await reports_service.get_spending_report(
        user_id, date(2025, 1, 1), date(2025, 1, 31), "category"
    )
    assert spending[0]["amount_minor"] == 500

    with pytest.raises(ValidationError):
        await reports_service.get_spending_report(
            user_id, date(2025, 2, 1), date(2025, 1, 1), "category"
        )

    import_service = ImportService(FakeImportRepo(), FakeAccountRepo())
    job = await import_service.create_import_job(user_id, account_id, "uploads/test.csv", {})
    assert job.account_id == account_id

    # Verify constructors accept Protocol-compatible fakes for remaining services
    assert AuthService(repository=SimpleNamespace()) is not None
    assert CategoryService(repository=SimpleNamespace()) is not None
    assert (
        TransactionService(
            repository=SimpleNamespace(),
            account_repository=FakeAccountRepo(),
            category_repository=FakeCategoryLookup(),
        )
        is not None
    )
    assert (
        TransferService(
            repository=SimpleNamespace(),
            account_repository=FakeAccountRepo(),
            category_repository=FakeCategoryLookup(),
        )
        is not None
    )


async def test_router_resolves_overridden_service_via_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/test")
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setenv("SECRET_KEY", "a" * 32)
    monkeypatch.setenv("SMTP_HOST", "localhost")
    monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

    from finance.core.app_factory import create_app
    from finance.core.config import clear_settings_cache
    from finance.core.deps import get_current_user, get_reports_service

    clear_settings_cache()
    try:
        app = create_app()
        fake_user = SimpleNamespace(
            id=uuid4(),
            email="di@example.com",
            timezone="UTC",
        )

        class FakeReportsService:
            async def get_spending_report(
                self,
                user_id: Any,
                from_date: date,
                to_date: date,
                group_by: str,
                currency: str | None = None,
                user_tz: str = "UTC",
            ) -> list[dict[str, Any]]:
                return [
                    {
                        "group": "Injected (EUR)",
                        "amount_minor": 1234,
                        "count": 2,
                        "currency": "EUR",
                    }
                ]

        app.dependency_overrides[get_current_user] = lambda: fake_user
        app.dependency_overrides[get_reports_service] = FakeReportsService

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(
                "/api/reports/spending",
                params={"from": "2025-01-01", "to": "2025-01-31"},
            )

        assert resp.status_code == 200
        assert resp.json() == {
            "items": [{"group": "Injected (EUR)", "amount_minor": 1234, "count": 2}],
            "total_minor": 1234,
        }
    finally:
        clear_settings_cache()
