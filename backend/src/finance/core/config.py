from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_env: str = Field(default="development", validation_alias="APP_ENV")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")

    # Database
    database_url: str = Field(validation_alias="DATABASE_URL")
    database_url_file: str | None = Field(default=None, validation_alias="DATABASE_URL_FILE")

    # Redis
    redis_url: str = Field(validation_alias="REDIS_URL")
    redis_url_file: str | None = Field(default=None, validation_alias="REDIS_URL_FILE")

    # Security
    secret_key: str = Field(validation_alias="SECRET_KEY")
    secret_key_file: str | None = Field(default=None, validation_alias="SECRET_KEY_FILE")

    # SMTP / Email
    smtp_host: str = Field(validation_alias="SMTP_HOST")
    smtp_port: int = Field(default=587, validation_alias="SMTP_PORT")
    smtp_user: str = Field(validation_alias="SMTP_USER")
    smtp_password: str = Field(validation_alias="SMTP_PASSWORD")
    smtp_password_file: str | None = Field(default=None, validation_alias="SMTP_PASSWORD_FILE")
    mail_from: str = Field(validation_alias="MAIL_FROM")

    # Frontend
    frontend_url: str = Field(validation_alias="FRONTEND_URL")

    # Magic link
    magic_link_ttl_minutes: int = Field(default=15, validation_alias="MAGIC_LINK_TTL_MINUTES")
    magic_link_rate_limit_per_email_per_hour: int = Field(
        default=5, validation_alias="MAGIC_LINK_RATE_LIMIT_PER_EMAIL_PER_HOUR"
    )
    magic_link_rate_limit_per_ip_per_hour: int = Field(
        default=20, validation_alias="MAGIC_LINK_RATE_LIMIT_PER_IP_PER_HOUR"
    )

    # Session
    session_ttl_days: int = Field(default=30, validation_alias="SESSION_TTL_DAYS")

    @field_validator("secret_key")
    @classmethod
    def _secret_key_min_length(cls, v: str) -> str:
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters")
        return v

    @field_validator("app_env")
    @classmethod
    def _validate_app_env(cls, v: str) -> str:
        if v not in ("development", "staging", "production", "test"):
            raise ValueError("APP_ENV must be one of: development, staging, production, test")
        return v

    def _resolve_file_secret(self, value: str | None, file_value: str | None) -> str | None:
        """File-based secret takes precedence if both are set."""
        if file_value:
            path = Path(file_value)
            if not path.is_file():
                raise ValueError(f"Secret file not found: {file_value}")
            return path.read_text().strip()
        return value

    @property
    def resolved_database_url(self) -> str:
        result = self._resolve_file_secret(self.database_url, self.database_url_file)
        assert result is not None
        return result

    @property
    def resolved_redis_url(self) -> str:
        result = self._resolve_file_secret(self.redis_url, self.redis_url_file)
        assert result is not None
        return result

    @property
    def resolved_secret_key(self) -> str:
        result = self._resolve_file_secret(self.secret_key, self.secret_key_file)
        assert result is not None
        return result

    @property
    def resolved_smtp_password(self) -> str:
        result = self._resolve_file_secret(self.smtp_password, self.smtp_password_file)
        assert result is not None
        return result

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
