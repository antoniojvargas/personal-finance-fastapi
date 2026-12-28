"""Pydantic schema contract for WebSocket messages emitted on /api/ws."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, RootModel

TransactionEventType = Literal[
    "transaction.created",
    "transaction.updated",
    "transaction.deleted",
]

ImportJobStatus = Literal["pending", "running", "done", "failed"]


class ImportProgressPayload(BaseModel):
    """Progress payload published by the arq worker on import:{user_id}."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    status: ImportJobStatus
    total: int
    processed: int
    inserted: int
    duplicates: int
    errors_count: int


class LedgerEventPayload(BaseModel):
    """Domain payload published by RedisEventPublisher on ledger:{user_id}."""

    model_config = ConfigDict(extra="forbid")

    type: TransactionEventType
    user_id: str
    transaction_id: str
    account_id: str
    booked_on: str
    amount_minor: int
    amount_major: str
    description: str
    category_id: str | None = None
    notes: str | None = None
    currency: str


class RawPayload(BaseModel):
    """Fallback payload when a Redis message cannot be decoded as JSON."""

    model_config = ConfigDict(extra="forbid")

    raw: str


class ImportProgressMessage(BaseModel):
    """WebSocket envelope for CSV import progress updates."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["import_progress"]
    payload: ImportProgressPayload


class LedgerUpdateMessage(BaseModel):
    """WebSocket envelope for real-time ledger updates."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["ledger_update"]
    payload: LedgerEventPayload | RawPayload


class NotificationMessage(BaseModel):
    """Fallback WebSocket envelope for unrecognized Redis channels."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["notification"]
    payload: dict[str, Any]


RealtimeMessage = Annotated[
    ImportProgressMessage | LedgerUpdateMessage | NotificationMessage,
    Field(discriminator="type"),
]


class RealtimeMessageEnvelope(RootModel[RealtimeMessage]):
    """Root JSON Schema wrapper for any server-to-client /api/ws message."""


def build_realtime_json_schema() -> dict[str, Any]:
    """Build the deterministic JSON Schema for WebSocket messages."""
    schema = RealtimeMessageEnvelope.model_json_schema()
    schema["title"] = "RealtimeMessage"
    schema["$id"] = "https://personal-finance.local/schemas/realtime.schema.json"
    return schema
