"""Redis Pub/Sub implementation of EventPublisher."""

from __future__ import annotations

import json
from datetime import date
from uuid import UUID

import redis.asyncio as redis
import structlog

from finance.core.config import get_settings
from finance.core.events import EventPublisher, TransactionEvent

logger = structlog.get_logger(__name__)


class RedisEventPublisher(EventPublisher):
    """Publishes domain events to Redis Pub/Sub channels.

    Failures are logged as warnings but never propagated to avoid
    breaking the primary write operation.
    """

    def __init__(self) -> None:
        self._client: redis.Redis | None = None

    async def _get_client(self) -> redis.Redis:
        """Get or create Redis client."""
        if self._client is None:
            settings = get_settings()
            self._client = redis.from_url(  # type: ignore[no-untyped-call]
                settings.resolved_redis_url,
                encoding="utf-8",
                decode_responses=True,
            )
        return self._client

    async def _publish(self, channel: str, event: TransactionEvent) -> None:
        """Publish event to Redis channel.

        Failures are caught and logged as warnings - never propagated.
        """
        try:
            client = await self._get_client()
            payload = json.dumps(event.to_dict())
            await client.publish(channel, payload)
        except Exception as e:
            # Log warning but never fail the write operation
            logger.warning(
                "event_publish_failed",
                channel=channel,
                error=str(e),
                event_type=event.type,
            )

    async def publish_event(self, event: TransactionEvent) -> None:
        """Publish a TransactionEvent directly to the user's ledger channel."""
        await self._publish(f"ledger:{event.user_id}", event)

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
        event = TransactionEvent(
            type="transaction.created",
            user_id=user_id,
            transaction_id=transaction_id,
            account_id=account_id,
            booked_on=booked_on,
            amount_minor=amount_minor,
            description=description,
            category_id=category_id,
            notes=notes,
            currency=currency,
        )
        await self._publish(f"ledger:{user_id}", event)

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
        event = TransactionEvent(
            type="transaction.updated",
            user_id=user_id,
            transaction_id=transaction_id,
            account_id=account_id,
            booked_on=booked_on,
            amount_minor=amount_minor,
            description=description,
            category_id=category_id,
            notes=notes,
            currency=currency,
        )
        await self._publish(f"ledger:{user_id}", event)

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
        event = TransactionEvent(
            type="transaction.deleted",
            user_id=user_id,
            transaction_id=transaction_id,
            account_id=account_id,
            booked_on=booked_on,
            amount_minor=amount_minor,
            description=description,
            category_id=category_id,
            notes=notes,
            currency=currency,
        )
        await self._publish(f"ledger:{user_id}", event)


# Global publisher instance
_event_publisher: RedisEventPublisher | None = None


async def get_event_publisher() -> RedisEventPublisher:
    """Get or create the global event publisher."""
    global _event_publisher
    if _event_publisher is None:
        _event_publisher = RedisEventPublisher()
    return _event_publisher


async def close_event_publisher() -> None:
    """Close the event publisher (for shutdown)."""
    global _event_publisher
    if _event_publisher and _event_publisher._client:
        await _event_publisher._client.aclose()
        _event_publisher = None
