import hashlib
import secrets
from typing import Any

from finance.core.config import get_settings


def hash_token(token: str) -> str:
    """Return SHA-256 hex digest of a token."""
    return hashlib.sha256(token.encode()).hexdigest()


def generate_token(length: int = 32) -> str:
    """Generate a cryptographically secure random token."""
    return secrets.token_urlsafe(length)


def generate_session_id() -> str:
    """Generate a session ID (32 bytes = 256 bits)."""
    return secrets.token_hex(32)


def hash_session_id(session_id: str) -> str:
    """Hash a session ID for storage in Redis."""
    return hashlib.sha256(session_id.encode()).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a password against its hash (placeholder for future use)."""
    import bcrypt

    return bcrypt.checkpw(password.encode(), password_hash.encode())


def hash_password(password: str) -> str:
    """Hash a password (placeholder for future use)."""
    import bcrypt

    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


class CSRFProtection:
    """CSRF protection for state-changing operations (if needed in future)."""

    def __init__(self) -> None:
        self.settings = get_settings()

    def generate_csrf_token(self) -> str:
        return generate_token(32)

    def verify_csrf_token(self, token: str, expected: str) -> bool:
        return secrets.compare_digest(token, expected)