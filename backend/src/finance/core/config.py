import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


def _read_secret_file(file_path: str | None) -> str | None:
    """Read secret from file if path provided."""
    if not file_path:
        return None
    path = Path(file_path)
    if not path.is_file():
        raise ValueError(f"Secret file not found: {file_path}")
    return path.read_text().strip()


def _get_env(key: str, default: str | None = None) -> str | None:
    """Get environment variable."""
    return os.environ.get(key, default)


def _get_env_int(key: str, default: int) -> int:
    """Get environment variable as int with default."""
    value = os.environ.get(key)
    if value is None:
        return default
    return int(value)


class Settings(BaseModel):
    # App
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")

    # Database
    database_url: str
    database_url_file: str | None = None

    # Redis
    redis_url: str
    redis_url_file: str | None = None

    # Security
    secret_key: str
    secret_key_file: str | None = None

    # SMTP / Email
    smtp_host: str
    smtp_port: int = Field(default=587)
    smtp_user: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_password_file: str | None = None
    mail_from: str

    # Frontend
    frontend_url: str

    # Magic link
    magic_link_ttl_minutes: int = Field(default=15)
    magic_link_rate_limit_per_email_per_hour: int = Field(default=5)
    magic_link_rate_limit_per_ip_per_hour: int = Field(default=20)

    # Session
    session_ttl_days: int = Field(default=30)

    # CSV Import
    import_upload_dir: str = Field(default="/data/uploads")
    import_max_file_size_mb: int = Field(default=5)

    @property
    def resolved_database_url(self) -> str:
        return self.database_url

    @property
    def resolved_redis_url(self) -> str:
        return self.redis_url

    @property
    def resolved_secret_key(self) -> str:
        return self.secret_key

    @property
    def resolved_smtp_password(self) -> str:
        return self.smtp_password

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env == "development"


def _load_raw_settings() -> dict[str, Any]:
    """Load raw settings from environment variables."""
    return {
        "app_env": _get_env("APP_ENV", "development"),
        "log_level": _get_env("LOG_LEVEL", "INFO"),
        "database_url": _get_env("DATABASE_URL"),
        "database_url_file": _get_env("DATABASE_URL_FILE"),
        "redis_url": _get_env("REDIS_URL"),
        "redis_url_file": _get_env("REDIS_URL_FILE"),
        "secret_key": _get_env("SECRET_KEY"),
        "secret_key_file": _get_env("SECRET_KEY_FILE"),
        "smtp_host": _get_env("SMTP_HOST"),
        "smtp_port": _get_env_int("SMTP_PORT", 587),
        "smtp_user": _get_env("SMTP_USER", ""),
        "smtp_password": _get_env("SMTP_PASSWORD", ""),
        "smtp_password_file": _get_env("SMTP_PASSWORD_FILE"),
        "mail_from": _get_env("MAIL_FROM"),
        "frontend_url": _get_env("FRONTEND_URL"),
        "magic_link_ttl_minutes": _get_env_int("MAGIC_LINK_TTL_MINUTES", 15),
        "magic_link_rate_limit_per_email_per_hour": _get_env_int(
            "MAGIC_LINK_RATE_LIMIT_PER_EMAIL_PER_HOUR", 5
        ),
        "magic_link_rate_limit_per_ip_per_hour": _get_env_int(
            "MAGIC_LINK_RATE_LIMIT_PER_IP_PER_HOUR", 20
        ),
        "session_ttl_days": _get_env_int("SESSION_TTL_DAYS", 30),
        "import_upload_dir": _get_env("IMPORT_UPLOAD_DIR", "/data/uploads"),
        "import_max_file_size_mb": _get_env_int("IMPORT_MAX_FILE_SIZE_MB", 5),
    }


def _resolve_file_secrets(data: dict[str, Any]) -> None:
    """Resolve file-based secrets in place."""
    file_mappings = [
        ("database_url_file", "database_url"),
        ("redis_url_file", "redis_url"),
        ("secret_key_file", "secret_key"),
        ("smtp_password_file", "smtp_password"),
    ]
    for file_key, target_key in file_mappings:
        if data.get(file_key):
            data[target_key] = _read_secret_file(data[file_key])


def _validate_required_fields(data: dict[str, Any]) -> None:
    """Validate required fields are present."""
    required = {
        "database_url": "DATABASE_URL",
        "redis_url": "REDIS_URL",
        "secret_key": "SECRET_KEY",
        "smtp_host": "SMTP_HOST",
        "mail_from": "MAIL_FROM",
        "frontend_url": "FRONTEND_URL",
    }
    if data.get("app_env") not in ("development", "test"):
        required = {
            **required,
            "smtp_user": "SMTP_USER",
            "smtp_password": "SMTP_PASSWORD",
        }
    for key, name in required.items():
        if not data.get(key):
            raise ValueError(f"{name} is required")


def _validate_constraints(data: dict[str, Any]) -> None:
    """Validate field constraints."""
    if data.get("secret_key") and len(data["secret_key"]) < 32:
        raise ValueError("SECRET_KEY must be at least 32 characters")
    if data.get("app_env") not in ("development", "staging", "production", "test"):
        raise ValueError("APP_ENV must be one of: development, staging, production, test")


def _load_settings_from_env() -> dict[str, Any]:
    """Load settings from environment variables, resolve file secrets, and validate."""
    data = _load_raw_settings()
    _resolve_file_secrets(data)
    _validate_required_fields(data)
    _validate_constraints(data)
    return data


# Global cache for settings
_settings_cache: Settings | None = None


def get_settings() -> Settings:
    """Load and validate settings from environment."""
    global _settings_cache
    if _settings_cache is None:
        data = _load_settings_from_env()
        _settings_cache = Settings.model_validate(data)
    return _settings_cache


def clear_settings_cache() -> None:
    """Clear the settings cache (for testing)."""
    global _settings_cache
    _settings_cache = None
