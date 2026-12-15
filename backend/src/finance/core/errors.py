from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError as PydanticValidationError

from finance.core.logging import get_logger

logger = get_logger(__name__)


class AppError(Exception):
    """Base application error."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        super().__init__(message)


class AppValidationError(AppError):
    def __init__(
        self, message: str = "Validation error", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(status.HTTP_422_UNPROCESSABLE_ENTITY, "VALIDATION_ERROR", message, details)


class Unauthorized(AppError):
    def __init__(
        self, message: str = "Unauthorized", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(status.HTTP_401_UNAUTHORIZED, "UNAUTHORIZED", message, details)


class Forbidden(AppError):
    def __init__(
        self, message: str = "Forbidden", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(status.HTTP_403_FORBIDDEN, "FORBIDDEN", message, details)


class NotFound(AppError):
    def __init__(
        self, message: str = "Not found", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(status.HTTP_404_NOT_FOUND, "NOT_FOUND", message, details)


class Conflict(AppError):
    def __init__(
        self, message: str = "Conflict", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(status.HTTP_409_CONFLICT, "CONFLICT", message, details)


class InternalError(AppError):
    def __init__(
        self, message: str = "Internal server error", details: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", message, details)


def _error_response(
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details or []}},
    )


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    logger.warning("app_error", code=exc.code, message=exc.message, details=exc.details)
    return _error_response(exc.status_code, exc.code, exc.message, exc.details)


async def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"field": ".".join(str(x) for x in error["loc"]), "issue": error["msg"]}
        for error in exc.errors()
    ]
    logger.warning("validation_error", details=details)
    return _error_response(
        status.HTTP_422_UNPROCESSABLE_ENTITY, "VALIDATION_ERROR", "Validation error", details
    )


async def pydantic_validation_error_handler(
    _: Request, exc: PydanticValidationError
) -> JSONResponse:
    details = [
        {"field": ".".join(str(x) for x in error["loc"]), "issue": error["msg"]}
        for error in exc.errors()
    ]
    logger.warning("pydantic_validation_error", details=details)
    return _error_response(
        status.HTTP_422_UNPROCESSABLE_ENTITY, "VALIDATION_ERROR", "Validation error", details
    )


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled_error", path=request.url.path, error=str(exc))
    return _error_response(
        status.HTTP_500_INTERNAL_SERVER_ERROR, "INTERNAL_ERROR", "Internal server error"
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(PydanticValidationError, pydantic_validation_error_handler)  # type: ignore[arg-type]
    app.add_exception_handler(Exception, unhandled_error_handler)
