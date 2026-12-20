"""Export OpenAPI schema to JSON file."""

import json
import os
import sys
import tempfile
from pathlib import Path

# Set dummy environment variables BEFORE importing finance modules
# These are only needed for OpenAPI schema generation, not for actual runtime
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-chars-long")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test:test@localhost:5432/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
os.environ.setdefault("SMTP_HOST", "localhost")
os.environ.setdefault("SMTP_PORT", "1025")
os.environ.setdefault("SMTP_USER", "test")
os.environ.setdefault("SMTP_PASSWORD", "test")
os.environ.setdefault("MAIL_FROM", "noreply@test.local")
os.environ.setdefault("FRONTEND_URL", "http://localhost:5173")
os.environ.setdefault(
    "IMPORT_UPLOAD_DIR", str(Path(tempfile.gettempdir()) / "finance-test-uploads")
)

# Ensure backend directory is in path for settings
sys.path.insert(0, str(Path(__file__).parent.parent))

from finance.main import create_app


def export_openapi(output_path: Path) -> None:
    """Export the OpenAPI schema to a JSON file."""
    app = create_app()
    openapi_schema = app.openapi()
    output_path.write_text(json.dumps(openapi_schema, indent=2, sort_keys=True))
    print(f"OpenAPI schema exported to {output_path}")


if __name__ == "__main__":
    output_file = Path(__file__).parent.parent.parent / "openapi.json"
    export_openapi(output_file)
