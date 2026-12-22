"""Event publishing interface for real-time updates."""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import event as sa_event
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session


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

    async def publish_event(self, event: TransactionEvent) -> None:
        """Dispatch a TransactionEvent to the matching publish method."""
        if event.type == "transaction.created":
            await self.publish_transaction_created(
                user_id=event.user_id,
                transaction_id=event.transaction_id,
                account_id=event.account_id,
                booked_on=event.booked_on,
                amount_minor=event.amount_minor,
                description=event.description,
                category_id=event.category_id,
                notes=event.notes,
                currency=event.currency,
            )
        elif event.type == "transaction.updated":
            await self.publish_transaction_updated(
                user_id=event.user_id,
                transaction_id=event.transaction_id,
                account_id=event.account_id,
                booked_on=event.booked_on,
                amount_minor=event.amount_minor,
                description=event.description,
                category_id=event.category_id,
                notes=event.notes,
                currency=event.currency,
            )
        elif event.type == "transaction.deleted":
            await self.publish_transaction_deleted(
                user_id=event.user_id,
                transaction_id=event.transaction_id,
                account_id=event.account_id,
                booked_on=event.booked_on,
                amount_minor=event.amount_minor,
                description=event.description,
                category_id=event.category_id,
                notes=event.notes,
                currency=event.currency,
            )


class NoOpEventPublisher(EventPublisher):
    """No-op implementation for testing or when events are disabled."""

    async def publish_event(self, event: TransactionEvent) -> None:
        pass

    async def publish_transaction_created(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def publish_transaction_updated(self, *args: Any, **kwargs: Any) -> None:
        pass

    async def publish_transaction_deleted(self, *args: Any, **kwargs: Any) -> None:
        pass


OUTBOX_INFO_KEY = "outbox"
AFTER_COMMIT_KEY = "after_commit_callbacks"
_OutboxEntry = tuple[EventPublisher, TransactionEvent]
_AfterCommitCallback = Callable[[], Coroutine[Any, Any, None]]
_pending_publish_tasks: set[asyncio.Task[None]] = set()
_outbox_listeners_registered = False


def _flush_outbox(sync_session: Session) -> None:
    """Publish queued outbox events and run callbacks after the DB transaction commits."""
    entries: list[_OutboxEntry] = sync_session.info.pop(OUTBOX_INFO_KEY, [])
    callbacks: list[_AfterCommitCallback] = sync_session.info.pop(AFTER_COMMIT_KEY, [])
    if not entries and not callbacks:
        return

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    for publisher, domain_event in entries:
        task = loop.create_task(publisher.publish_event(domain_event))
        _pending_publish_tasks.add(task)
        task.add_done_callback(_pending_publish_tasks.discard)

    for callback in callbacks:
        task = loop.create_task(callback())
        _pending_publish_tasks.add(task)
        task.add_done_callback(_pending_publish_tasks.discard)


def _discard_outbox(sync_session: Session) -> None:
    """Discard queued outbox events and callbacks when the DB transaction rolls back."""
    sync_session.info.pop(OUTBOX_INFO_KEY, None)
    sync_session.info.pop(AFTER_COMMIT_KEY, None)


def ensure_outbox_listeners() -> None:
    """Register SQLAlchemy after_commit / after_rollback outbox listeners once."""
    global _outbox_listeners_registered
    if _outbox_listeners_registered:
        return
    sa_event.listen(Session, "after_commit", _flush_outbox)
    sa_event.listen(Session, "after_rollback", _discard_outbox)
    _outbox_listeners_registered = True


def enqueue_outbox_event(
    session: AsyncSession,
    publisher: EventPublisher,
    domain_event: TransactionEvent,
) -> None:
    """Append a domain event to session.info['outbox'] for post-commit publishing."""
    ensure_outbox_listeners()
    outbox: list[_OutboxEntry] = session.info.setdefault(OUTBOX_INFO_KEY, [])
    outbox.append((publisher, domain_event))


def enqueue_after_commit(
    session: AsyncSession,
    callback: _AfterCommitCallback,
) -> None:
    """Schedule an async callback to run only after the DB transaction commits."""
    ensure_outbox_listeners()
    callbacks: list[_AfterCommitCallback] = session.info.setdefault(AFTER_COMMIT_KEY, [])
    callbacks.append(callback)
