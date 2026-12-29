"""Polyfactory SQLAlchemy factories and convenience model fixtures."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime

import pytest
from polyfactory.factories.sqlalchemy_factory import SQLAlchemyFactory
from sqlalchemy.ext.asyncio import AsyncSession

from finance.modules.accounts import models as accounts_models
from finance.modules.auth import models as auth_models
from finance.modules.budgets import models as budgets_models
from finance.modules.categories import models as categories_models
from finance.modules.imports import models as imports_models
from finance.modules.transactions import models as transactions_models


class UserFactory(SQLAlchemyFactory[auth_models.User]):
    """Factory for User model."""

    __model__ = auth_models.User
    __session_persistence__ = "flush"

    email = "test@example.com"
    display_name = "Test User"
    base_currency = "EUR"
    timezone = "Europe/Madrid"


class LoginTokenFactory(SQLAlchemyFactory[auth_models.LoginToken]):
    """Factory for LoginToken model."""

    __model__ = auth_models.LoginToken
    __session_persistence__ = "flush"

    user_id = None
    token_hash = secrets.token_hex(32)
    expires_at = datetime.now(UTC)
    used_at = None


class SessionFactory(SQLAlchemyFactory[auth_models.Session]):
    """Factory for Session model."""

    __model__ = auth_models.Session
    __session_persistence__ = "flush"

    user_id = None
    session_hash = secrets.token_hex(32)
    expires_at = datetime.now(UTC)
    revoked_at = None
    user_agent = "test-agent"
    ip_address = "127.0.0.1"


class AccountFactory(SQLAlchemyFactory[accounts_models.Account]):
    """Factory for Account model."""

    __model__ = accounts_models.Account
    __session_persistence__ = "flush"

    user_id = None
    name = "Test Account"
    type = "checking"
    currency = "EUR"
    opening_balance_minor = 0
    archived_at = None


class TransactionFactory(SQLAlchemyFactory[transactions_models.Transaction]):
    """Factory for Transaction model."""

    __model__ = transactions_models.Transaction
    __session_persistence__ = "flush"

    user_id = None
    account_id = None
    booked_on = datetime.now(UTC).date()
    amount_minor = 1000
    description = "Test transaction"
    category_id = None
    transfer_id = None
    import_hash = None
    notes = None


class CategoryFactory(SQLAlchemyFactory[categories_models.Category]):
    """Factory for Category model."""

    __model__ = categories_models.Category
    __session_persistence__ = "flush"

    user_id = None
    parent_id = None
    name = "Test Category"
    kind = "expense"


class CategoryRuleFactory(SQLAlchemyFactory[categories_models.CategoryRule]):
    """Factory for CategoryRule model."""

    __model__ = categories_models.CategoryRule
    __session_persistence__ = "flush"

    user_id = None
    pattern = "test pattern"
    match_type = "contains"
    category_id = None
    priority = 0


class BudgetFactory(SQLAlchemyFactory[budgets_models.Budget]):
    """Factory for Budget model."""

    __model__ = budgets_models.Budget
    __session_persistence__ = "flush"

    user_id = None
    category_id = None
    month = datetime.now(UTC).replace(day=1).date()
    limit_minor = 50000


class ImportJobFactory(SQLAlchemyFactory[imports_models.ImportJob]):
    """Factory for ImportJob model."""

    __model__ = imports_models.ImportJob
    __session_persistence__ = "flush"

    user_id = None
    account_id = None
    status = imports_models.ImportStatus.PENDING
    total = 0
    processed = 0
    inserted = 0
    duplicates = 0
    errors: dict[str, str] = {}
    mapping: dict[str, str | None] = {}
    file_path = None


@pytest.fixture
def user_factory(db_session: AsyncSession) -> type[UserFactory]:
    """User factory with session bound."""
    UserFactory.set_session(db_session)  # type: ignore[attr-defined]
    return UserFactory


@pytest.fixture
def login_token_factory(db_session: AsyncSession) -> type[LoginTokenFactory]:
    """LoginToken factory with session bound."""
    LoginTokenFactory.set_session(db_session)  # type: ignore[attr-defined]
    return LoginTokenFactory


@pytest.fixture
def session_factory_model(db_session: AsyncSession) -> type[SessionFactory]:
    """Session factory with session bound."""
    SessionFactory.set_session(db_session)  # type: ignore[attr-defined]
    return SessionFactory


@pytest.fixture
def account_factory(db_session: AsyncSession) -> type[AccountFactory]:
    """Account factory with session bound."""
    AccountFactory.set_session(db_session)  # type: ignore[attr-defined]
    return AccountFactory


@pytest.fixture
def transaction_factory(db_session: AsyncSession) -> type[TransactionFactory]:
    """Transaction factory with session bound."""
    TransactionFactory.set_session(db_session)  # type: ignore[attr-defined]
    return TransactionFactory


@pytest.fixture
def category_factory(db_session: AsyncSession) -> type[CategoryFactory]:
    """Category factory with session bound."""
    CategoryFactory.set_session(db_session)  # type: ignore[attr-defined]
    return CategoryFactory


@pytest.fixture
def category_rule_factory(db_session: AsyncSession) -> type[CategoryRuleFactory]:
    """CategoryRule factory with session bound."""
    CategoryRuleFactory.set_session(db_session)  # type: ignore[attr-defined]
    return CategoryRuleFactory


@pytest.fixture
def budget_factory(db_session: AsyncSession) -> type[BudgetFactory]:
    """Budget factory with session bound."""
    BudgetFactory.set_session(db_session)  # type: ignore[attr-defined]
    return BudgetFactory


@pytest.fixture
def import_job_factory(db_session: AsyncSession) -> type[ImportJobFactory]:
    """ImportJob factory with session bound."""
    ImportJobFactory.set_session(db_session)  # type: ignore[attr-defined]
    return ImportJobFactory


@pytest.fixture
async def test_user(user_factory: UserFactory) -> auth_models.User:
    """Create and persist a test user."""
    return await user_factory.create_async()


@pytest.fixture
async def test_account(
    account_factory: AccountFactory, test_user: auth_models.User
) -> accounts_models.Account:
    """Create and persist a test account for the test user."""
    return await account_factory.create_async(user_id=test_user.id)


@pytest.fixture
async def test_category(
    category_factory: CategoryFactory, test_user: auth_models.User
) -> categories_models.Category:
    """Create and persist a test expense category for the test user."""
    return await category_factory.create_async(user_id=test_user.id, kind="expense")


@pytest.fixture
async def test_income_category(
    category_factory: CategoryFactory, test_user: auth_models.User
) -> categories_models.Category:
    """Create and persist a test income category for the test user."""
    return await category_factory.create_async(user_id=test_user.id, kind="income")


@pytest.fixture
async def test_transaction(
    transaction_factory: TransactionFactory,
    test_user: auth_models.User,
    test_account: accounts_models.Account,
) -> transactions_models.Transaction:
    """Create and persist a test transaction."""
    return await transaction_factory.create_async(
        user_id=test_user.id,
        account_id=test_account.id,
        amount_minor=1000,
        description="Test transaction",
    )
