from fastapi import APIRouter, Cookie, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from finance.core.config import get_settings
from finance.core.errors import Unauthorized
from finance.core.logging import get_logger
from finance.core.mail import Mailer, create_mailer
from finance.core.sessions import SessionManager, get_session_manager
from finance.db.engine import get_session
from finance.modules.auth.schemas import (
    LogoutResponse,
    MagicLinkRequest,
    MagicLinkResponse,
    MeResponse,
    VerifyRequest,
    VerifyResponse,
)
from finance.modules.auth.service import AuthService

logger = get_logger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])

settings = get_settings()


def get_auth_service(
    session: AsyncSession = Depends(get_session),
    mailer: Mailer = Depends(create_mailer),
    session_manager: SessionManager = Depends(get_session_manager),
) -> AuthService:
    from finance.modules.auth.repository import AuthRepository

    return AuthService(AuthRepository(session), mailer, session_manager)


async def get_current_user_id(
    session: str | None = Cookie(default=None, alias="session"),
    auth_service: AuthService = Depends(get_auth_service),
) -> str:
    if not session:
        raise Unauthorized("Not authenticated")

    user_id = await auth_service.validate_session(session)
    if not user_id:
        raise Unauthorized("Invalid or expired session")

    return str(user_id)


@router.post("/magic-link", response_model=MagicLinkResponse, status_code=status.HTTP_202_ACCEPTED)
async def request_magic_link(
    request: MagicLinkRequest,
    auth_service: AuthService = Depends(get_auth_service),
) -> MagicLinkResponse:
    await auth_service.request_magic_link(request.email)
    return MagicLinkResponse()


@router.post("/verify", response_model=VerifyResponse, status_code=status.HTTP_200_OK)
async def verify_magic_link(
    request: VerifyRequest,
    response: Response,
    auth_service: AuthService = Depends(get_auth_service),
) -> VerifyResponse:
    user_id, session_id = await auth_service.verify_magic_link(request.token)

    response.set_cookie(
        key="session",
        value=session_id,
        httponly=True,
        secure=not settings.is_development,
        samesite="lax",
        max_age=settings.session_ttl_days * 24 * 60 * 60,
        path="/",
    )

    logger.info("magic_link_verified", user_id=str(user_id))
    return VerifyResponse()


@router.get("/me", response_model=MeResponse)
async def get_me(user_id: str = Depends(get_current_user_id)) -> MeResponse:
    # In a real implementation, fetch user from DB
    # This is a placeholder - the service would return the user
    return MeResponse(
        id=user_id,
        email="user@example.com",
        display_name="User",
        base_currency="EUR",
        timezone="Europe/Madrid",
        created_at="2024-01-01T00:00:00Z",
    )


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    response: Response,
    session: str | None = Cookie(default=None, alias="session"),
    auth_service: AuthService = Depends(get_auth_service),
) -> LogoutResponse:
    if session:
        await auth_service.logout(session)

    response.delete_cookie(
        key="session", path="/", httponly=True, secure=not settings.is_development
    )
    return LogoutResponse()


@router.post("/logout-all", response_model=LogoutResponse)
async def logout_all(
    response: Response,
    user_id: str = Depends(get_current_user_id),
    auth_service: AuthService = Depends(get_auth_service),
) -> LogoutResponse:
    await auth_service.logout_all(user_id)

    response.delete_cookie(
        key="session", path="/", httponly=True, secure=not settings.is_development
    )
    return LogoutResponse()
