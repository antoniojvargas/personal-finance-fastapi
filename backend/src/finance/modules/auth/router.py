from typing import Any

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.clock import Clock, get_clock
from finance.core.cookies import clear_session_cookie, set_session_cookie
from finance.core.errors import Unauthorized
from finance.core.logging import get_logger
from finance.core.mail import Mailer, create_mailer
from finance.core.openapi import generate_unique_operation_id
from finance.core.ratelimit import rate_limit_magic_link
from finance.core.sessions import SessionManager, get_session_manager
from finance.db.engine import get_session
from finance.modules.auth.models import User
from finance.modules.auth.schemas import (
    LogoutResponse,
    MagicLinkRequest,
    MagicLinkResponse,
    MeResponse,
    VerifyRequest,
    VerifyResponse,
)
from finance.modules.auth.service import AuthService
from finance.modules.categories.repository import CategoryRepository
from finance.modules.categories.service import CategoryService

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/auth",
    tags=["auth"],
    generate_unique_id_function=generate_unique_operation_id,
)


def get_settings_cached() -> Any:
    """Lazy settings getter to avoid import-time validation."""
    from finance.core.config import get_settings as _get_settings

    return _get_settings()


def get_auth_service(
    session: AsyncSession = Depends(get_session),
    mailer: Mailer = Depends(create_mailer),
    session_manager: SessionManager = Depends(get_session_manager),
    clock: Clock = Depends(get_clock),
) -> AuthService:
    from finance.modules.auth.repository import AuthRepository

    category_service = CategoryService(CategoryRepository(session))
    return AuthService(
        AuthRepository(session, clock=clock),
        mailer,
        session_manager,
        category_service,
        clock=clock,
    )


async def get_current_user(
    session: str | None = Cookie(default=None, alias="session"),
    auth_service: AuthService = Depends(get_auth_service),
    db_session: AsyncSession = Depends(get_session),
) -> User:
    """Get current authenticated user from session cookie.

    Returns the User object if authenticated, raises Unauthorized (401) with
    standard error envelope otherwise.
    """
    if not session:
        raise Unauthorized("Not authenticated")

    user_id = await auth_service.validate_session(session)
    if not user_id:
        raise Unauthorized("Invalid or expired session")

    # Fetch user from database
    stmt = select(User).where(User.id == user_id)
    result = await db_session.execute(stmt)
    user = result.scalar_one_or_none()

    if user is None:
        # User was deleted but session still exists - revoke session
        await auth_service.logout(session)
        raise Unauthorized("User not found")

    return user


@router.post("/magic-link", response_model=MagicLinkResponse, status_code=status.HTTP_202_ACCEPTED)
async def request_magic_link(
    request: Request,
    body: MagicLinkRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> MagicLinkResponse:
    # Rate limiting: 5/hr per email, 20/hr per IP
    await rate_limit_magic_link(request, body.email)

    await auth_service.request_magic_link(body.email)
    return MagicLinkResponse()


@router.post("/verify", response_model=VerifyResponse, status_code=status.HTTP_200_OK)
async def verify_magic_link(
    request: VerifyRequest,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
) -> VerifyResponse:
    user_id, session_id = await auth_service.verify_magic_link(request.token)

    set_session_cookie(response, session_id)

    logger.info("magic_link_verified", user_id=str(user_id))
    return VerifyResponse()


@router.get("/me", response_model=MeResponse)
async def get_me(user: User = Depends(get_current_user)) -> MeResponse:
    """Get current authenticated user's profile."""
    return MeResponse(
        id=str(user.id),
        email=user.email,
        display_name=user.display_name,
        base_currency=user.base_currency,
        timezone=user.timezone,
        created_at=user.created_at.isoformat(),
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    response: Response,
    session: str | None = Cookie(default=None, alias="session"),
    auth_service: AuthService = Depends(get_auth_service),
) -> LogoutResponse:
    if session:
        await auth_service.logout(session)

    clear_session_cookie(response)
    return LogoutResponse()


@router.post("/logout-all", response_model=LogoutResponse)
async def logout_all(
    response: Response,
    user: User = Depends(get_current_user),
    auth_service: AuthService = Depends(get_auth_service),
) -> LogoutResponse:
    await auth_service.logout_all(user.id)

    clear_session_cookie(response)
    return LogoutResponse()
