import hashlib
import secrets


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
