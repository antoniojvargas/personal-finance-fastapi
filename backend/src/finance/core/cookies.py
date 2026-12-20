"""Centralized cookie configuration and helpers."""

from __future__ import annotations

from typing import Literal

from fastapi import Response

from finance.core.config import get_settings

SESSION_COOKIE_NAME = "session"
SESSION_COOKIE_PATH = "/"
SESSION_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
SESSION_COOKIE_HTTPONLY = True


def _get_cookie_settings() -> tuple[bool, int]:
    """Get cookie settings from config (lazy to avoid import-time validation)."""
    settings = get_settings()
    return not settings.is_development, settings.session_ttl_days * 24 * 60 * 60


def set_session_cookie(response: Response, session_id: str) -> None:
    """Set the session cookie with standardized settings."""
    secure, max_age = _get_cookie_settings()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        httponly=SESSION_COOKIE_HTTPONLY,
        secure=secure,
        samesite=SESSION_COOKIE_SAMESITE,
        max_age=max_age,
        path=SESSION_COOKIE_PATH,
    )


def clear_session_cookie(response: Response) -> None:
    """Clear the session cookie."""
    secure, _ = _get_cookie_settings()
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path=SESSION_COOKIE_PATH,
        httponly=SESSION_COOKIE_HTTPONLY,
        secure=secure,
        samesite=SESSION_COOKIE_SAMESITE,
    )
