from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Callable, TypeVar

import psycopg2

from hotel_booking.reservations import BookingService

logger = logging.getLogger(__name__)
T = TypeVar("T")


class ReadFrom(str, Enum):
    REPLICA = "replica"
    PRIMARY = "primary"


@dataclass(frozen=True)
class ReadAnswer[T]:
    value: T
    source: ReadFrom


class ReadYourWrites:
    COOKIE_NAME = "hotel-wrote-at"

    def __init__(
        self,
        window: timedelta = timedelta(seconds=5),
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        if window.total_seconds() < 0:
            raise ValueError("read-your-writes window cannot be negative")
        self.window = window
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def now(self) -> datetime:
        current = self._clock()
        if current.tzinfo is None:
            raise ValueError("read-your-writes clock must return a timezone-aware datetime")
        return current.astimezone(timezone.utc)

    def cookie_value(self) -> str:
        return str(int(self.now().timestamp() * 1000))

    def choose(self, cookie_value: str | None) -> ReadFrom:
        if cookie_value is None or not cookie_value.isascii() or not cookie_value.isdigit():
            return ReadFrom.REPLICA
        try:
            written_at = datetime.fromtimestamp(int(cookie_value) / 1000, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return ReadFrom.REPLICA
        age = self.now() - written_at
        if timedelta(0) <= age < self.window:
            return ReadFrom.PRIMARY
        return ReadFrom.REPLICA


class ReadRouter:
    """Routes reads to the requested service and falls back only on database connectivity errors."""

    def __init__(
        self,
        primary: Callable[[], BookingService],
        replica: Callable[[], BookingService],
    ) -> None:
        self._primary = primary
        self._replica = replica

    def run(self, wanted: ReadFrom, work: Callable[[BookingService], T]) -> ReadAnswer[T]:
        if wanted is ReadFrom.REPLICA:
            try:
                return ReadAnswer(work(self._replica()), ReadFrom.REPLICA)
            except (psycopg2.OperationalError, psycopg2.InterfaceError) as error:
                logger.warning(
                    "Replica read failed (%s); retrying on the primary",
                    " ".join(str(error).split()),
                )
        return ReadAnswer(work(self._primary()), ReadFrom.PRIMARY)
