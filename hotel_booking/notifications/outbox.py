from __future__ import annotations

import json
import logging
import threading

import psycopg2
import redis

from hotel_booking.notifications.email_service import DurableEmailService
from hotel_booking.notifications.relay import OutboxRelay

logger = logging.getLogger(__name__)


class PostgresOutboxNotificationSender:
    """Write the notification note through the caller's hotel transaction."""

    @staticmethod
    def stage_confirmation(cursor, reservation_id: str, payload: dict[str, object]) -> None:
        cursor.execute(
            """
            INSERT INTO outbox (event, reservation_id, payload)
            VALUES ('ReservationConfirmed', %s, %s::jsonb)
            ON CONFLICT (reservation_id, event) DO NOTHING
            """,
            (reservation_id, json.dumps(payload, separators=(",", ":"))),
        )


class OutboxWorkers:
    """Owns the relay and email-consumer loops for the app process."""

    def __init__(self, relay: OutboxRelay, email_service: DurableEmailService) -> None:
        self.relay = relay
        self.email_service = email_service
        self._stopping = threading.Event()
        self._threads = [
            threading.Thread(target=self._relay_loop, name="outbox-relay", daemon=True),
            threading.Thread(target=self._email_loop, name="outbox-email", daemon=True),
        ]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def close(self) -> None:
        self._stopping.set()
        for thread in self._threads:
            thread.join(timeout=3)

    def _relay_loop(self) -> None:
        while not self._stopping.is_set():
            try:
                if not self.relay.publish_one():
                    self._stopping.wait(0.25)
            except (psycopg2.Error, redis.RedisError):
                logger.exception("Outbox relay could not publish; durable notes will be retried")
                self._stopping.wait(1)

    def _email_loop(self) -> None:
        while not self._stopping.is_set():
            try:
                if not self.email_service.consume_once(block_ms=500):
                    self._stopping.wait(0.05)
            except (psycopg2.Error, redis.RedisError, OSError):
                logger.exception("Email consumer could not process broker notes; they remain pending")
                self._stopping.wait(1)
