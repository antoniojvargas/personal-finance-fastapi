"""Email mailing abstraction with SMTP and in-memory implementations."""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from jinja2 import Environment, FileSystemLoader, select_autoescape

from finance.core.config import get_settings

logger = logging.getLogger(__name__)


class Mailer(Protocol):
    """Protocol for sending emails."""

    async def send(
        self,
        to: str,
        subject: str,
        text: str,
        html: str | None = None,
    ) -> None:
        """Send an email."""
        ...

    async def send_magic_link(self, to: str, token: str) -> None:
        """Send a magic link email."""
        ...


class SmtpMailer:
    """Async SMTP mailer using aiosmtplib with Jinja2 templates."""

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        from_email: str,
        template_dir: Path,
        use_tls: bool = True,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_email = from_email
        self._use_tls = use_tls

        self._env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=select_autoescape(["html", "xml"]),
            enable_async=True,
        )

    async def send(
        self,
        to: str,
        subject: str,
        text: str,
        html: str | None = None,
    ) -> None:
        from email.message import EmailMessage

        import aiosmtplib

        msg = EmailMessage()
        msg["From"] = self._from_email
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(text)
        if html:
            msg.add_alternative(html, subtype="html")

        try:
            await aiosmtplib.send(
                msg,
                hostname=self._host,
                port=self._port,
                username=self._username or None,
                password=self._password or None,
                start_tls=self._use_tls,
            )
            logger.info("Email sent to %s", to)
        except Exception as exc:
            logger.exception("Failed to send email to %s", to)
            raise MailError(f"Failed to send email: {exc}") from exc

    async def send_magic_link(self, to: str, token: str) -> None:
        settings = get_settings()
        verify_url = f"{settings.frontend_url}/auth/verify?token={token}"

        template = self._env.get_template("magic_link.html")
        html = await template.render_async(
            verify_url=verify_url, ttl_minutes=settings.magic_link_ttl_minutes
        )

        text_template = self._env.get_template("magic_link.txt")
        text = await text_template.render_async(
            verify_url=verify_url, ttl_minutes=settings.magic_link_ttl_minutes
        )

        await self.send(
            to=to,
            subject="Your login link for Personal Finance",
            text=text,
            html=html,
        )


class InMemoryMailer:
    """In-memory mailer for testing - stores sent emails for inspection."""

    def __init__(self) -> None:
        self.sent_emails: list[SentEmail] = []
        self._lock = asyncio.Lock()

    async def send(
        self,
        to: str,
        subject: str,
        text: str,
        html: str | None = None,
    ) -> None:
        async with self._lock:
            self.sent_emails.append(SentEmail(to=to, subject=subject, text=text, html=html))
            logger.debug("In-memory email captured for %s", to)

    async def send_magic_link(self, to: str, token: str) -> None:
        settings = get_settings()
        verify_url = f"{settings.frontend_url}/auth/verify?token={token}"

        ttl = settings.magic_link_ttl_minutes
        text = (
            f"Hi,\n\n"
            f"Click the link below to sign in (expires in {ttl} minutes):\n\n"
            f"{verify_url}\n\n"
            f"If you didn't request this, ignore this email."
        )

        html = (
            f"<p>Hi,</p>"
            f"<p>Click the link below to sign in (expires in {ttl} minutes):</p>"
            f'<p><a href="{verify_url}">{verify_url}</a></p>'
            f"<p>If you didn't request this, ignore this email.</p>"
        )

        await self.send(
            to=to,
            subject="Your login link for Personal Finance",
            text=text,
            html=html,
        )

    def clear(self) -> None:
        """Clear captured emails."""
        self.sent_emails.clear()

    def get_last_email(self) -> SentEmail | None:
        """Get the last sent email."""
        return self.sent_emails[-1] if self.sent_emails else None

    def get_emails_for(self, to: str) -> list[SentEmail]:
        """Get all emails sent to a specific address."""
        return [e for e in self.sent_emails if e.to == to]


@dataclass(frozen=True)
class SentEmail:
    """Captured email for testing."""

    to: str
    subject: str
    text: str
    html: str | None


class MailError(Exception):
    """Email sending error."""

    pass


def create_mailer() -> Mailer:
    """Factory to create the appropriate mailer based on environment."""
    settings = get_settings()

    use_smtp = os.environ.get("MAILER_BACKEND", "").lower() == "smtp"
    if settings.app_env == "test" and not use_smtp:
        return InMemoryMailer()

    template_dir = Path(__file__).parent / "templates"
    return SmtpMailer(
        host=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_user,
        password=settings.resolved_smtp_password,
        from_email=settings.mail_from,
        template_dir=template_dir,
        use_tls=settings.smtp_port == 587,  # STARTTLS on 587, implicit TLS on 465
    )
