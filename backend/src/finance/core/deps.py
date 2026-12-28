"""Centralized typed FastAPI dependencies."""

from typing import Annotated

import redis.asyncio as redis
from arq.connections import ArqRedis
from fastapi import Cookie, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import HTTPConnection

from finance.core.clock import Clock, get_clock
from finance.core.config import Settings, get_settings
from finance.core.errors import Unauthorized
from finance.core.event_publisher import get_event_publisher
from finance.core.events import EventPublisher, NoOpEventPublisher
from finance.core.mail import Mailer, create_mailer
from finance.core.sessions import SessionManager, get_session_manager
from finance.db.engine import get_session
from finance.modules.accounts.repository import AccountRepository
from finance.modules.accounts.service import AccountService
from finance.modules.auth.models import User
from finance.modules.auth.repository import AuthRepository
from finance.modules.auth.service import AuthService
from finance.modules.budgets.repository import BudgetRepository
from finance.modules.budgets.service import BudgetService
from finance.modules.categories.repository import CategoryRepository
from finance.modules.categories.service import CategoryService
from finance.modules.imports.repository import ImportRepository
from finance.modules.imports.service import ImportService
from finance.modules.reports.repository import ReportsRepository
from finance.modules.reports.service import ReportsService
from finance.modules.transactions.repository import TransactionRepository
from finance.modules.transactions.service import TransactionService
from finance.modules.transfers.repository import TransferRepository
from finance.modules.transfers.service import TransferService


def get_settings_dep(conn: HTTPConnection) -> Settings:
    """Return Settings attached to app.state when available, otherwise load from env."""
    settings: Settings | None = getattr(conn.app.state, "settings", None)
    return settings if settings is not None else get_settings()


def get_arq_pool_dep(conn: HTTPConnection) -> ArqRedis | None:
    """Return the lifespan-managed arq pool when available, otherwise None."""
    pool: ArqRedis | None = getattr(conn.app.state, "arq_pool", None)
    return pool


async def get_event_publisher_dep() -> EventPublisher:
    """Return the event publisher, falling back to NoOpEventPublisher on initialization error."""
    try:
        return await get_event_publisher()
    except Exception:
        return NoOpEventPublisher()


SessionDep = Annotated[AsyncSession, Depends(get_session)]
ClockDep = Annotated[Clock, Depends(get_clock)]
SettingsDep = Annotated[Settings, Depends(get_settings_dep)]
MailerDep = Annotated[Mailer, Depends(create_mailer)]
SessionManagerDep = Annotated[SessionManager, Depends(get_session_manager)]
ArqPoolDep = Annotated[ArqRedis | None, Depends(get_arq_pool_dep)]
EventPublisherDep = Annotated[EventPublisher, Depends(get_event_publisher_dep)]


def get_redis_dep(
    conn: HTTPConnection,
    session_manager: SessionManagerDep,
) -> redis.Redis:
    """Return the lifespan-managed Redis client, falling back to SessionManager's client."""
    client: redis.Redis | None = getattr(conn.app.state, "redis", None)
    if client is not None:
        return client
    return session_manager.redis


RedisDep = Annotated[redis.Redis, Depends(get_redis_dep)]


async def get_current_user(
    session_manager: SessionManagerDep,
    db_session: SessionDep,
    session: str | None = Cookie(default=None, alias="session"),
) -> User:
    """Get current authenticated user from session cookie.

    Returns the User object if authenticated, raises Unauthorized (401) with
    standard error envelope otherwise.
    """
    if not session:
        raise Unauthorized("Not authenticated")

    user_id = await session_manager.validate_session(session)
    if not user_id:
        raise Unauthorized("Invalid or expired session")

    stmt = select(User).where(User.id == user_id)
    result = await db_session.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        await session_manager.revoke_session(session)
        raise Unauthorized("User not found")

    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


# Repository dependencies
def get_account_repository(session: SessionDep, clock: ClockDep) -> AccountRepository:
    return AccountRepository(session, clock=clock)


def get_auth_repository(session: SessionDep, clock: ClockDep) -> AuthRepository:
    return AuthRepository(session, clock=clock)


def get_budget_repository(session: SessionDep) -> BudgetRepository:
    return BudgetRepository(session)


def get_category_repository(session: SessionDep) -> CategoryRepository:
    return CategoryRepository(session)


def get_import_repository(session: SessionDep) -> ImportRepository:
    return ImportRepository(session)


def get_reports_repository(session: SessionDep, clock: ClockDep) -> ReportsRepository:
    return ReportsRepository(session, clock=clock)


def get_transaction_repository(session: SessionDep) -> TransactionRepository:
    return TransactionRepository(session)


def get_transfer_repository(session: SessionDep) -> TransferRepository:
    return TransferRepository(session)


AccountRepoDep = Annotated[AccountRepository, Depends(get_account_repository)]
AuthRepoDep = Annotated[AuthRepository, Depends(get_auth_repository)]
BudgetRepoDep = Annotated[BudgetRepository, Depends(get_budget_repository)]
CategoryRepoDep = Annotated[CategoryRepository, Depends(get_category_repository)]
ImportRepoDep = Annotated[ImportRepository, Depends(get_import_repository)]
ReportsRepoDep = Annotated[ReportsRepository, Depends(get_reports_repository)]
TransactionRepoDep = Annotated[TransactionRepository, Depends(get_transaction_repository)]
TransferRepoDep = Annotated[TransferRepository, Depends(get_transfer_repository)]


# Service dependencies
def get_category_service(repository: CategoryRepoDep) -> CategoryService:
    return CategoryService(repository)


CategoryServiceDep = Annotated[CategoryService, Depends(get_category_service)]


def get_account_service(repository: AccountRepoDep) -> AccountService:
    return AccountService(repository)


def get_auth_service(
    repository: AuthRepoDep,
    mailer: MailerDep,
    session_manager: SessionManagerDep,
    category_service: CategoryServiceDep,
    clock: ClockDep,
) -> AuthService:
    return AuthService(repository, mailer, session_manager, category_service, clock=clock)


def get_budget_service(
    repository: BudgetRepoDep,
    category_repository: CategoryRepoDep,
) -> BudgetService:
    return BudgetService(repository, category_repository)


def get_import_service(
    repository: ImportRepoDep,
    account_repository: AccountRepoDep,
) -> ImportService:
    return ImportService(repository, account_repository)


def get_reports_service(repository: ReportsRepoDep) -> ReportsService:
    return ReportsService(repository)


def get_transaction_service(
    repository: TransactionRepoDep,
    account_repository: AccountRepoDep,
    category_repository: CategoryRepoDep,
    event_publisher: EventPublisherDep,
) -> TransactionService:
    return TransactionService(
        repository,
        account_repository,
        category_repository,
        event_publisher=event_publisher,
    )


def get_transfer_service(
    repository: TransferRepoDep,
    account_repository: AccountRepoDep,
    category_repository: CategoryRepoDep,
) -> TransferService:
    return TransferService(repository, account_repository, category_repository)


AccountServiceDep = Annotated[AccountService, Depends(get_account_service)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
BudgetServiceDep = Annotated[BudgetService, Depends(get_budget_service)]
ImportServiceDep = Annotated[ImportService, Depends(get_import_service)]
ReportsServiceDep = Annotated[ReportsService, Depends(get_reports_service)]
TransactionServiceDep = Annotated[TransactionService, Depends(get_transaction_service)]
TransferServiceDep = Annotated[TransferService, Depends(get_transfer_service)]

__all__ = [
    "AccountRepoDep",
    "AccountServiceDep",
    "ArqPoolDep",
    "AuthRepoDep",
    "AuthServiceDep",
    "BudgetRepoDep",
    "BudgetServiceDep",
    "CategoryRepoDep",
    "CategoryServiceDep",
    "ClockDep",
    "CurrentUser",
    "EventPublisherDep",
    "ImportRepoDep",
    "ImportServiceDep",
    "MailerDep",
    "RedisDep",
    "ReportsRepoDep",
    "ReportsServiceDep",
    "SessionDep",
    "SessionManagerDep",
    "SettingsDep",
    "TransactionRepoDep",
    "TransactionServiceDep",
    "TransferRepoDep",
    "TransferServiceDep",
    "get_account_repository",
    "get_account_service",
    "get_arq_pool_dep",
    "get_auth_repository",
    "get_auth_service",
    "get_budget_repository",
    "get_budget_service",
    "get_category_repository",
    "get_category_service",
    "get_current_user",
    "get_event_publisher_dep",
    "get_import_repository",
    "get_import_service",
    "get_redis_dep",
    "get_reports_repository",
    "get_reports_service",
    "get_settings_dep",
    "get_transaction_repository",
    "get_transaction_service",
    "get_transfer_repository",
    "get_transfer_service",
]
