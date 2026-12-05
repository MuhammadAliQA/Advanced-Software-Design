from __future__ import annotations

from contextlib import closing
from typing import Callable

import psycopg2

from hotel_booking.notifications.broker import RedisStreamBroker


class OutboxRelay:
    """Publish durable hotel outbox rows before marking them as sent."""

    def __init__(
        self,
        hotel_dsn: str,
        broker: RedisStreamBroker,
        *,
        connect: Callable = psycopg2.connect,
    ) -> None:
        self.hotel_dsn = hotel_dsn
        self.broker = broker
        self._connect = connect

    def publish_one(self) -> bool:
        with closing(self._connect(self.hotel_dsn)) as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT id, event, reservation_id, payload
                        FROM outbox
                        WHERE sent = FALSE
                        ORDER BY id
                        LIMIT 1
                        FOR UPDATE SKIP LOCKED
                        """
                    )
                    row = cur.fetchone()
                    if row is None:
                        return False
                    note_id, event, reservation_id, payload = row
                    self.broker.publish(note_id, event, reservation_id, payload)
                    cur.execute("UPDATE outbox SET sent = TRUE WHERE id = %s", (note_id,))
        return True
