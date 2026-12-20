"""Event publishing interface for real-time updates."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID


@dataclass(frozen=True, slots=True)
class TransactionEvent:
    """Event representing a transaction change."""

    type: str  # "transaction.created" | "transaction.updated" | "transaction.deleted"
    user_id: UUID
    transaction_id: UUID
    account_id: UUID
    booked_on: date
    amount_minor: int
    description: str
    category_id: UUID | None
    notes: str | None
    currency: str  # Account currency for frontend formatting

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "type": self.type,
            "user_id": str(self.user_id),
            "transaction_id": str(self.transaction_id),
            "account_id": str(self.account_id),
            "booked_on": self.booked_on.isoformat(),
            "amount_minor": self.amount_minor,
            "amount_major": str(Decimal(self.amount_minor) / Decimal(100)),
            "description": self.description,
            "category_id": str(self.category_id) if self.category_id else None,
            "notes": self.notes,
            "currency": self.currency,
        }


class EventPublisher(ABC):
    """Abstract interface for publishing domain events."""

    @abstractmethod
    async def publish_transaction_created(
        self,
        user_id: UUID,
        transaction_id: UUID,
        account_id: UUID,
        booked_on: date,
        amount_minor: int,
        description: str,
        category_id: UUID | None,
        notes: str | None,
        currency: str,
    ) -> None:
        """Publish transaction created event."""
        pass

    @abstractmethod
    async def publish_transaction_updated(
        self,
        user_id: UUID,
        transaction_id: UUID,
        account_id: UUID,
        booked_on: date,
        amount_minor: int,
        description: str,
        category_id: UUID | None,
        notes: str | None,
        currency: str,
    ) -> None:
        """Publish transaction updated event."""
        pass

    @abstractmethod
    async def publish_transaction_deleted(
        self,
        user_id: UUID,
        transaction_id: UUID,
        account_id: UUID,
        booked_on: date,
        amount_minor: int,
        description: str,
        category_id: UUID | None,
        notes: str | None,
        currency: str,
    ) -> None:
        """Publish transaction deleted event."""
        pass


class NoOpEventPublisher(EventPublisher):
    """No-op implementation for testing or when events are disabled."""

    async def publish_transaction_created(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def publish_transaction_updated(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def publish_transaction_deleted(self, *args: Any, **kwargs: Any) -> None:
        pass
