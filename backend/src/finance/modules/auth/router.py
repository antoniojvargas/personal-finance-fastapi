from fastapi import APIRouter, Cookie, Request, Response, status

from finance.core.cookies import clear_session_cookie, set_session_cookie
from finance.core.deps import AuthServiceDep, CurrentUser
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

logger = get_logger(__name__)

router = APIRouter(
    prefix="/api/auth",
    tags=["auth"],
    generate_unique_id_function=generate_unique_operation_id,
)


@router.post("/magic-link", response_model=MagicLinkResponse, status_code=status.HTTP_202_ACCEPTED)
async def request_magic_link(
    request: Request,
    body: MagicLinkRequest,
    auth_service: AuthServiceDep,
) -> MagicLinkResponse:
    # Rate limiting: 5/hr per email, 20/hr per IP
    await rate_limit_magic_link(request, body.email)

    await auth_service.request_magic_link(body.email)
    return MagicLinkResponse()


@router.post("/verify", response_model=VerifyResponse, status_code=status.HTTP_200_OK)
async def verify_magic_link(
    request: VerifyRequest,
    response: Response,
    auth_service: AuthServiceDep,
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
    auth_service: AuthServiceDep,
    session: str | None = Cookie(default=None, alias="session"),
) -> LogoutResponse:
    if session:
        await auth_service.logout(session)

    clear_session_cookie(response)
    return LogoutResponse()


@router.post("/logout-all", response_model=LogoutResponse)
async def logout_all(
    response: Response,
    user: CurrentUser,
    auth_service: AuthServiceDep,
) -> LogoutResponse:
    await auth_service.logout_all(user.id)

    clear_session_cookie(response)
    return LogoutResponse()
