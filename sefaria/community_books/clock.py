"""The time source for community-book code.

Every timestamp the service writes or compares comes from a Clock, so tests can
pin time instead of patching datetime. Times are naive UTC, the form pymongo
returns for the dates already stored on community books."""

from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC).replace(tzinfo=None)
