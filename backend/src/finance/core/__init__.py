"""Core package."""

from finance.core.cookies import (
    SESSION_COOKIE_HTTPONLY,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_PATH,
    SESSION_COOKIE_SAMESITE,
    clear_session_cookie,
    set_session_cookie,
)
from finance.core.mail import (
    InMemoryMailer,
    Mailer,
    MailError,
    SentEmail,
    SmtpMailer,
    create_mailer,
)
from finance.core.ratelimit import RateLimitExceeded, rate_limit_magic_link
from finance.core.sessions import (
    SessionManager,
    close_session_manager,
    get_session_manager,
    set_session_manager,
)

__all__ = [
    "SESSION_COOKIE_HTTPONLY",
    "SESSION_COOKIE_NAME",
    "SESSION_COOKIE_PATH",
    "SESSION_COOKIE_SAMESITE",
    "InMemoryMailer",
    "MailError",
    "Mailer",
    "RateLimitExceeded",
    "SentEmail",
    "SessionManager",
    "SmtpMailer",
    "clear_session_cookie",
    "close_session_manager",
    "create_mailer",
    "get_session_manager",
    "rate_limit_magic_link",
    "set_session_cookie",
    "set_session_manager",
]
