import os
import tempfile
from pathlib import Path

import pytest

from finance.core.config import clear_settings_cache, get_settings


class TestSettings:
    def setup_method(self) -> None:
        """Clear settings cache before each test."""
        clear_settings_cache()
        # Clear relevant environment variables
        for key in [
            "APP_ENV",
            "LOG_LEVEL",
            "DATABASE_URL",
            "DATABASE_URL_FILE",
            "REDIS_URL",
            "REDIS_URL_FILE",
            "SECRET_KEY",
            "SECRET_KEY_FILE",
            "SMTP_HOST",
            "SMTP_PORT",
            "SMTP_USER",
            "SMTP_PASSWORD",
            "SMTP_PASSWORD_FILE",
            "MAIL_FROM",
            "FRONTEND_URL",
            "MAGIC_LINK_TTL_MINUTES",
            "MAGIC_LINK_RATE_LIMIT_PER_EMAIL_PER_HOUR",
            "MAGIC_LINK_RATE_LIMIT_PER_IP_PER_HOUR",
            "SESSION_TTL_DAYS",
        ]:
            if key in os.environ:
                del os.environ[key]

    def test_valid_settings_from_env(self) -> None:
        """Test that settings can be loaded from environment variables."""
        os.environ["APP_ENV"] = "development"
        os.environ["LOG_LEVEL"] = "DEBUG"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "a" * 32
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        settings = get_settings()

        assert settings.app_env == "development"
        assert settings.log_level == "DEBUG"
        assert settings.database_url == "postgresql+asyncpg://user:pass@localhost:5432/db"
        assert settings.redis_url == "redis://localhost:6379/0"
        assert settings.secret_key == "a" * 32
        assert settings.smtp_host == "smtp.example.com"
        assert settings.smtp_port == 587
        assert settings.smtp_user == "user"
        assert settings.smtp_password == "pass"
        assert settings.mail_from == "noreply@example.com"
        assert settings.frontend_url == "http://localhost:5173"

    def test_secret_key_too_short_raises_error(self) -> None:
        """Test that SECRET_KEY shorter than 32 chars raises ValidationError."""
        os.environ["APP_ENV"] = "development"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "short"
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        with pytest.raises(ValueError) as exc_info:
            get_settings()

        assert "SECRET_KEY must be at least 32 characters" in str(exc_info.value)

    def test_invalid_app_env_raises_error(self) -> None:
        """Test that invalid APP_ENV raises ValidationError."""
        os.environ["APP_ENV"] = "invalid"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "a" * 32
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        with pytest.raises(ValueError) as exc_info:
            get_settings()

        assert "APP_ENV must be one of" in str(exc_info.value)

    def test_file_secret_takes_precedence(self) -> None:
        """Test that *_FILE secrets take precedence over plain values."""
        with tempfile.TemporaryDirectory() as tmpdir:
            secret_file = Path(tmpdir) / "secret.txt"
            # File secret must be at least 32 chars to pass validation
            secret_file.write_text("file-secret-value-that-is-long-enough")

            os.environ["APP_ENV"] = "development"
            os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
            os.environ["REDIS_URL"] = "redis://localhost:6379/0"
            os.environ["SECRET_KEY"] = "plain-secret-value"
            os.environ["SECRET_KEY_FILE"] = str(secret_file)
            os.environ["SMTP_HOST"] = "smtp.example.com"
            os.environ["SMTP_PORT"] = "587"
            os.environ["SMTP_USER"] = "user"
            os.environ["SMTP_PASSWORD"] = "plain-pass"
            os.environ["SMTP_PASSWORD_FILE"] = str(secret_file)
            os.environ["MAIL_FROM"] = "noreply@example.com"
            os.environ["FRONTEND_URL"] = "http://localhost:5173"

            settings = get_settings()

            assert settings.resolved_secret_key == "file-secret-value-that-is-long-enough"
            assert settings.resolved_smtp_password == "file-secret-value-that-is-long-enough"

    def test_missing_secret_file_raises_error(self) -> None:
        """Test that missing secret file raises ValueError."""
        os.environ["APP_ENV"] = "development"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "a" * 32
        os.environ["SECRET_KEY_FILE"] = "/nonexistent/path"
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        with pytest.raises(ValueError) as exc_info:
            get_settings()

        assert "Secret file not found" in str(exc_info.value)

    def test_get_settings_cached(self) -> None:
        """Test that get_settings returns cached instance."""
        os.environ["APP_ENV"] = "development"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "a" * 32
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        settings1 = get_settings()
        settings2 = get_settings()

        assert settings1 is settings2

    def test_is_production_property(self) -> None:
        """Test is_production property."""
        os.environ["APP_ENV"] = "production"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "a" * 32
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        settings = get_settings()

        assert settings.is_production is True
        assert settings.is_development is False

    def test_is_development_property(self) -> None:
        """Test is_development property."""
        os.environ["APP_ENV"] = "development"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "a" * 32
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        settings = get_settings()

        assert settings.is_development is True
        assert settings.is_production is False

    def test_default_values(self) -> None:
        """Test that default values are used when not provided."""
        os.environ["APP_ENV"] = "development"
        os.environ["DATABASE_URL"] = "postgresql+asyncpg://user:pass@localhost:5432/db"
        os.environ["REDIS_URL"] = "redis://localhost:6379/0"
        os.environ["SECRET_KEY"] = "a" * 32
        os.environ["SMTP_HOST"] = "smtp.example.com"
        os.environ["SMTP_PORT"] = "587"
        os.environ["SMTP_USER"] = "user"
        os.environ["SMTP_PASSWORD"] = "pass"
        os.environ["MAIL_FROM"] = "noreply@example.com"
        os.environ["FRONTEND_URL"] = "http://localhost:5173"

        settings = get_settings()

        assert settings.log_level == "INFO"
        assert settings.smtp_port == 587
        assert settings.magic_link_ttl_minutes == 15
        assert settings.magic_link_rate_limit_per_email_per_hour == 5
        assert settings.magic_link_rate_limit_per_ip_per_hour == 20
        assert settings.session_ttl_days == 30
