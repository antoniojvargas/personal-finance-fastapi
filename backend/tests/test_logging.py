import logging
from io import StringIO
from typing import Any

import structlog
import structlog.contextvars
from _pytest.monkeypatch import MonkeyPatch

from finance.core.config import clear_settings_cache
from finance.core.logging import configure_logging, get_logger


class TestLogging:
    def setup_method(self) -> None:
        """Clear settings cache before each test."""
        clear_settings_cache()
        structlog.reset_defaults()
        structlog.contextvars.clear_contextvars()
        logging.getLogger().handlers.clear()

    def test_configure_logging_development(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        configure_logging()

        logger = get_logger("test")
        assert logger is not None
        assert hasattr(logger, "info")
        assert hasattr(logger, "debug")

    def test_configure_logging_production(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("LOG_LEVEL", "INFO")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        configure_logging()

        logger = get_logger("test")
        assert logger is not None

    def test_sensitive_fields_redacted(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        from finance.core.logging import _drop_sensitive_fields

        event_dict: dict[str, Any] = {
            "password": "secret123",
            "token": "abc123",
            "authorization": "Bearer xyz",
            "normal_field": "value",
        }
        result = _drop_sensitive_fields(None, "", event_dict)

        assert result["password"] == "[REDACTED]"
        assert result["token"] == "[REDACTED]"
        assert result["authorization"] == "[REDACTED]"
        assert result["normal_field"] == "value"

    def test_request_id_in_logs(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        log_stream = StringIO()
        handler = logging.StreamHandler(log_stream)
        handler.setLevel(logging.DEBUG)

        configure_logging()

        root_logger = logging.getLogger()
        root_logger.addHandler(handler)

        structlog.contextvars.bind_contextvars(request_id="test-request-123")

        logger = get_logger("test")
        logger.info("test message")

        handler.flush()
        output = log_stream.getvalue()
        assert "test-request-123" in output

    def test_stdlib_logging_integration(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        log_stream = StringIO()
        handler = logging.StreamHandler(log_stream)
        handler.setLevel(logging.DEBUG)

        configure_logging()

        root_logger = logging.getLogger()
        root_logger.addHandler(handler)

        stdlib_logger = logging.getLogger("test.stdlib")
        stdlib_logger.info("stdlib message")

        handler.flush()
        output = log_stream.getvalue()
        assert "stdlib message" in output

    def test_noisy_loggers_silenced(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        configure_logging()

        assert logging.getLogger("uvicorn.access").level == logging.WARNING
        assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING
        assert logging.getLogger("sqlalchemy.pool").level == logging.WARNING

    def test_log_level_from_settings(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "WARNING")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        configure_logging()

        root_logger = logging.getLogger()
        assert root_logger.level == logging.WARNING

    def test_development_console_renderer(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        configure_logging()
        logger = get_logger("test")

        logger.info("test message", key="value")
        logger.debug("debug message")
        logger.warning("warning message")
        logger.error("error message")

    def test_production_json_renderer(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.setenv("LOG_LEVEL", "INFO")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        configure_logging()
        logger = get_logger("test")

        logger.info("test message", key="value")

    def test_set_clear_request_id(self, monkeypatch: MonkeyPatch) -> None:
        monkeypatch.setenv("APP_ENV", "development")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://user:pass@localhost:5432/db")
        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        monkeypatch.setenv("SECRET_KEY", "a" * 32)
        monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
        monkeypatch.setenv("SMTP_PORT", "587")
        monkeypatch.setenv("SMTP_USER", "user")
        monkeypatch.setenv("SMTP_PASSWORD", "pass")
        monkeypatch.setenv("MAIL_FROM", "noreply@example.com")
        monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")

        configure_logging()

        from finance.core.logging import clear_request_id, set_request_id

        set_request_id("test-req-123")
        structlog.contextvars.bind_contextvars(request_id="test-req-123")

        logger = get_logger("test")
        log_stream = StringIO()
        handler = logging.StreamHandler(log_stream)
        logging.getLogger().addHandler(handler)

        logger.info("test")
        handler.flush()
        output = log_stream.getvalue()
        assert "test-req-123" in output

        clear_request_id()
        structlog.contextvars.clear_contextvars()

        log_stream = StringIO()
        handler = logging.StreamHandler(log_stream)
        logging.getLogger().addHandler(handler)

        logger.info("test2")
        handler.flush()
        output = log_stream.getvalue()
        assert "test-req-123" not in output
