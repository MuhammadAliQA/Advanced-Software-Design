from __future__ import annotations

import psycopg2

from hotel_booking.rooms.catalog import Room


class InMemoryRoomCatalog:
    """Xonalarni ro'yxatda saqlaydi. Faqat main.py yaratadi."""

    def __init__(self, rooms: list[Room]) -> None:
        self._rooms = list(rooms)

    def all(self) -> list[Room]:
        return list(self._rooms)


class PostgresRoomCatalog:
    """P07: xonalarni PostgreSQL rooms jadvalidan o'qiydi."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def all(self) -> list[Room]:
        with psycopg2.connect(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT number, type FROM rooms ORDER BY number")
                return [Room(number=row[0], type=row[1]) for row in cur.fetchall()]
