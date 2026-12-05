from __future__ import annotations

import json
import threading
from contextlib import closing
from datetime import date
from typing import Callable

import psycopg2

from hotel_booking.notifications import Confirmation, NotificationCounts
from hotel_booking.notifications.broker import RedisStreamBroker
from hotel_booking.notifications.internal import EmailNotificationSender


class DurableEmailService:
    """Consume broker notes, record each note ID, and suppress duplicate emails."""

    GROUP = "hotel-email"

    def __init__(
        self,
        hotel_dsn: str,
        broker: RedisStreamBroker,
        sender: EmailNotificationSender,
        *,
        connect: Callable = psycopg2.connect,
        consumer: str = "email-worker-1",
    ) -> None:
        self.hotel_dsn = hotel_dsn
        self.broker = broker
        self.sender = sender
        self._connect = connect
        self.consumer = consumer
        self._accepted = 0
        self._completed = 0
        self._lock = threading.Lock()

    def consume_once(self, block_ms: int = 0) -> int:
        messages = self.broker.read(self.GROUP, self.consumer, block_ms)
        handled = 0
        for _, entries in messages:
            for message_id, fields in entries:
                note_id = int(fields["note_id"])
                with closing(self._connect(self.hotel_dsn)) as conn:
                    with conn:
                        with conn.cursor() as cur:
                            cur.execute(
                                """
                                INSERT INTO emails (note_id) VALUES (%s)
                                ON CONFLICT (note_id) DO NOTHING
                                RETURNING note_id
                                """,
                                (note_id,),
                            )
                            cur.execute(
                                "SELECT sent_at FROM emails WHERE note_id = %s FOR UPDATE",
                                (note_id,),
                            )
                            email_row = cur.fetchone()
                            if email_row is None:
                                raise RuntimeError(f"Email inbox row for note {note_id} disappeared")
                            is_new = email_row[0] is None
                            if is_new:
                                payload = json.loads(fields["payload"])
                                self.sender.send_confirmation(
                                    Confirmation(
                                        payload["reservation_id"],
                                        payload["guest_email"],
                                        payload["room_number"],
                                        date.fromisoformat(payload["check_in"]),
                                        date.fromisoformat(payload["check_out"]),
                                    )
                                )
                                cur.execute(
                                    "UPDATE emails SET sent_at = now() WHERE note_id = %s",
                                    (note_id,),
                                )
                if is_new:
                    with self._lock:
                        self._accepted += 1
                        self._completed += 1
                self.broker.acknowledge(self.GROUP, message_id)
                handled += 1
        return handled

    def counts(self) -> NotificationCounts:
        with self._lock:
            return NotificationCounts(
                accepted=self._accepted,
                rejected=0,
                completed=self._completed,
                queued=0,
            )
