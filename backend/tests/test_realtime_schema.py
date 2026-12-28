"""Regression tests for the WebSocket Pydantic contract and exported JSON Schema."""

from __future__ import annotations

import json
import uuid
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from finance.core.events import TransactionEvent
from finance.core.realtime_schema import (
    RealtimeMessageEnvelope,
    build_realtime_json_schema,
)


def test_realtime_schema_matches_versioned_file() -> None:
    """The committed backend/realtime.schema.json must match Pydantic models."""
    schema_path = Path(__file__).parent.parent / "realtime.schema.json"
    assert schema_path.exists(), (
        f"Missing {schema_path}. Run 'uv run python -m finance.export_realtime_schema'."
    )

    versioned = json.loads(schema_path.read_text(encoding="utf-8"))
    generated = build_realtime_json_schema()
    assert versioned == generated, (
        "Versioned realtime.schema.json is out of sync with core/realtime_schema.py. "
        "Run 'uv run python -m finance.export_realtime_schema' to regenerate."
    )


def test_realtime_envelope_validates_all_wire_messages() -> None:
    """All real wire envelopes emitted by /api/ws validate against the schema."""
    import_msg = RealtimeMessageEnvelope.model_validate(
        {
            "type": "import_progress",
            "payload": {
                "job_id": str(uuid.uuid4()),
                "status": "done",
                "total": 2,
                "processed": 2,
                "inserted": 2,
                "duplicates": 0,
                "errors_count": 0,
            },
        }
    )
    assert import_msg.root.type == "import_progress"

    event = TransactionEvent(
        type="transaction.created",
        user_id=uuid.uuid4(),
        transaction_id=uuid.uuid4(),
        account_id=uuid.uuid4(),
        booked_on=date(2025, 1, 15),
        amount_minor=-2500,
        description="Coffee shop",
        category_id=None,
        notes=None,
        currency="EUR",
    )
    ledger_msg = RealtimeMessageEnvelope.model_validate(
        {"type": "ledger_update", "payload": event.to_dict()}
    )
    assert ledger_msg.root.type == "ledger_update"

    raw_msg = RealtimeMessageEnvelope.model_validate(
        {"type": "ledger_update", "payload": {"raw": "not-valid-json"}}
    )
    assert raw_msg.root.type == "ledger_update"

    notif_msg = RealtimeMessageEnvelope.model_validate(
        {"type": "notification", "payload": {"info": "hello"}}
    )
    assert notif_msg.root.type == "notification"


def test_realtime_envelope_rejects_unknown_fields_and_invalid_type() -> None:
    with pytest.raises(ValidationError):
        RealtimeMessageEnvelope.model_validate({"type": "unknown", "payload": {}})

    with pytest.raises(ValidationError):
        RealtimeMessageEnvelope.model_validate(
            {
                "type": "import_progress",
                "payload": {
                    "job_id": "1",
                    "status": "done",
                    "total": 1,
                    "processed": 1,
                    "inserted": 1,
                    "duplicates": 0,
                    "errors_count": 0,
                    "unexpected": True,
                },
            }
        )
