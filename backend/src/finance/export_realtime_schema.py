"""Export the WebSocket realtime message contract to JSON Schema."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from finance.core.realtime_schema import build_realtime_json_schema


def export_realtime_schema(output_path: Path) -> None:
    """Write the realtime WebSocket JSON Schema to output_path."""
    schema = build_realtime_json_schema()
    output_path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Realtime JSON Schema exported to {output_path}")


if __name__ == "__main__":
    output_file = Path(__file__).parent.parent.parent / "realtime.schema.json"
    export_realtime_schema(output_file)
