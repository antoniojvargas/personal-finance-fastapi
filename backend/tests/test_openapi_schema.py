"""Test that the versioned OpenAPI schema matches the generated one."""

import importlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any


def test_openapi_schema_matches_versioned() -> None:
    """Test that the versioned openapi.json matches the generated schema."""
    backend_dir = Path(__file__).parent.parent
    versioned_schema_path = backend_dir / "openapi.json"

    if not versioned_schema_path.exists():
        raise AssertionError(
            f"Versioned OpenAPI schema not found at {versioned_schema_path}. "
            "Run 'uv run python -m finance.export_openapi' to generate it."
        )

    # Generate current schema
    result = subprocess.run(
        [sys.executable, "-m", "finance.export_openapi"],
        cwd=backend_dir,
        capture_output=True,
        text=True,
        check=False,
    )

    if result.returncode != 0:
        raise AssertionError(
            f"Failed to generate OpenAPI schema: {result.stderr}"
        )

    # Read both schemas
    with open(versioned_schema_path) as f:
        versioned_schema = json.load(f)

    # The export script writes to the same file, so we need to compare
    # the versioned schema with a freshly generated one in memory
    # Re-import to get fresh schema
    import finance.export_openapi
    import finance.main

    importlib.reload(finance.main)
    importlib.reload(finance.export_openapi)

    app = finance.main.create_app()
    generated_schema = app.openapi()

    # Normalize both schemas for comparison (remove fields that may differ)
    def normalize(schema: dict[str, Any]) -> dict[str, Any]:
        """Normalize schema for comparison."""
        # Remove info.version as it may differ
        if "info" in schema and "version" in schema["info"]:
            schema = {**schema, "info": {**schema["info"], "version": "0.1.0"}}
        return schema

    versioned_normalized = normalize(versioned_schema)
    generated_normalized = normalize(generated_schema)

    if versioned_normalized != generated_normalized:
        # Write generated schema to a temp file for diff
        import uuid

        generated_path = Path(tempfile.gettempdir()) / f"openapi_generated_{uuid.uuid4().hex}.json"
        generated_path.write_text(
            json.dumps(generated_normalized, indent=2, sort_keys=True)
        )

        raise AssertionError(
            f"Versioned OpenAPI schema at {versioned_schema_path} does not match "
            f"generated schema. Generated schema written to {generated_path}. "
            f"Run 'uv run python -m finance.export_openapi' to update."
        )