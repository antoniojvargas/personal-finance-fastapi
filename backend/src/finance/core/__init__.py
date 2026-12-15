"""Core package."""

from finance.core.mail import (
    InMemoryMailer,
    Mailer,
    MailError,
    SentEmail,
    SmtpMailer,
    create_mailer,
)
from finance.core.sessions import (
    SessionManager,
    close_session_manager,
    get_session_manager,
    set_session_manager,
)

__all__ = [
    "InMemoryMailer",
    "MailError",
    "Mailer",
    "SentEmail",
    "SessionManager",
    "SmtpMailer",
    "close_session_manager",
    "create_mailer",
    "get_session_manager",
    "set_session_manager",
]