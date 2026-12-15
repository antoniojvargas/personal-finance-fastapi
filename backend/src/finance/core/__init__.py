"""Core package."""

from finance.core.mail import (
    InMemoryMailer,
    Mailer,
    MailError,
    SentEmail,
    SmtpMailer,
    create_mailer,
)

__all__ = [
    "InMemoryMailer",
    "MailError",
    "Mailer",
    "SentEmail",
    "SmtpMailer",
    "create_mailer",
]