from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from finance.core.cookies import clear_session_cookie, set_session_cookie
from finance.core.deps import (
    ClockDep,
    CurrentUser,
    MailerDep,
    SessionDep,
    SessionManagerDep,
)
from finance.core.logging import get_logger
from finance.core.openapi import generate_unique_operation_id
from finance.core.ratelimit import rate_limit_magic_link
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


def get_auth_service(
    session: SessionDep,
    mailer: MailerDep,
    session_manager: SessionManagerDep,
    clock: ClockDep,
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
async def get_me(user: CurrentUser) -> MeResponse:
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
    user: CurrentUser,
    auth_service: AuthService = Depends(get_auth_service),
) -> LogoutResponse:
    await auth_service.logout_all(user.id)

    clear_session_cookie(response)
    return LogoutResponse()
