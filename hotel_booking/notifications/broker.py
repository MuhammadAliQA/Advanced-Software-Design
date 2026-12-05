from __future__ import annotations

import json

import redis
from redis.exceptions import ResponseError


class RedisStreamBroker:
    """Durable Redis Streams adapter for notification notes."""

    def __init__(self, client: redis.Redis, stream: str = "notes") -> None:
        self.client = client
        self.stream = stream

    def publish(
        self, note_id: int, event: str, reservation_id: str, payload: dict[str, object]
    ) -> str:
        return self.client.xadd(
            self.stream,
            {
                "note_id": str(note_id),
                "event": event,
                "reservation_id": reservation_id,
                "payload": json.dumps(payload, separators=(",", ":")),
            },
        )

    def read(self, group: str, consumer: str, block_ms: int = 0):
        try:
            self.client.xgroup_create(self.stream, group, id="0", mkstream=True)
        except ResponseError as error:
            if "BUSYGROUP" not in str(error):
                raise
        _, claimed, _ = self.client.xautoclaim(
            self.stream, group, consumer, min_idle_time=30000, start_id="0-0", count=10
        )
        pending = self.client.xreadgroup(
            group, consumer, {self.stream: "0"}, count=10
        )
        entries: dict[str, dict[str, str]] = {}
        for batch in (claimed, *(rows for _, rows in pending)):
            for message_id, fields in batch:
                entries[message_id] = fields
        new = self.client.xreadgroup(
            group,
            consumer,
            {self.stream: ">"},
            count=10,
            block=block_ms if not entries and block_ms > 0 else None,
        )
        for _, rows in new:
            for message_id, fields in rows:
                entries[message_id] = fields
        return [(self.stream, list(entries.items()))] if entries else []

    def acknowledge(self, group: str, message_id: str) -> int:
        return self.client.xack(self.stream, group, message_id)

    def close(self) -> None:
        self.client.close()
