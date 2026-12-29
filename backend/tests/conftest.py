"""Pytest bootstrap: set test env vars before imports and load modular fixtures."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Set test environment BEFORE any finance or fixture module imports
os.environ.setdefault("PYTHONASYNCIODEBUG", "1")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-chars-long")
os.environ.setdefault("SMTP_HOST", "localhost")
os.environ.setdefault("SMTP_PORT", "1025")
os.environ.setdefault("SMTP_USER", "test")
os.environ.setdefault("SMTP_PASSWORD", "test")
os.environ.setdefault("MAIL_FROM", "noreply@test.local")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5173")
os.environ.setdefault(
    "IMPORT_UPLOAD_DIR", str(Path(tempfile.gettempdir()) / "finance-test-uploads")
)

pytest_plugins = [
    "tests.fixtures.environment",
    "tests.fixtures.database",
    "tests.fixtures.app",
    "tests.fixtures.factories",
]
