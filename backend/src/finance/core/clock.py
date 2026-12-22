"""Injectable clock abstraction for UTC instants and user-local calendar dates."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Protocol
from zoneinfo import ZoneInfo


class Clock(Protocol):
    """Provides the current UTC timestamp and local calendar date for a timezone."""

    def now(self) -> datetime:
        """Return the current timezone-aware UTC datetime."""
        ...

    def today(self, tz: str = "UTC") -> date:
        """Return today's calendar date in the given IANA timezone."""
        ...


class SystemClock:
    """Default production clock backed by the system wall clock."""

    def now(self) -> datetime:
        return datetime.now(UTC)

    def today(self, tz: str = "UTC") -> date:
        return self.now().astimezone(ZoneInfo(tz)).date()


_DEFAULT_CLOCK: Clock = SystemClock()


def get_clock() -> Clock:
    """FastAPI dependency returning the application Clock."""
    return _DEFAULT_CLOCK
