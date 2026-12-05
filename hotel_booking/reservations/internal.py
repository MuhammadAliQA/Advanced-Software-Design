from __future__ import annotations

from contextlib import closing, contextmanager
from threading import Lock
from typing import Iterator

import psycopg2
from psycopg2 import errors

from hotel_booking.reservations.booking import ReservationOverlapError
from hotel_booking.reservations.domain import (
    DateRange,
    Guest,
    Reservation,
    ReservationStatus,
)
from hotel_booking.rooms import Room
from hotel_booking.reservations.version_vectors import relation


class InMemoryReservationStore:
    """A thread-safe reservation store that keeps the database's booking invariant."""

    def __init__(self) -> None:
        self._rows: list[Reservation] = []
        self._idempotency: dict[str, tuple[str, str | None]] = {}
        self._next_id = 101
        self._lock = Lock()
        self.clashes: list[dict[str, object]] = []

    def count(self) -> int:
        with self._lock:
            return len(self._rows)

    def has_overlap(self, room: Room, stay: DateRange) -> bool:
        with self._lock:
            return any(row.blocks(room, stay) for row in self._rows)

    def room_is_in_service(self, room: Room) -> bool:
        return True

    def next_reservation_id(self) -> str:
        with self._lock:
            reservation_id = f"R{self._next_id}"
            self._next_id += 1
            return reservation_id

    def save(self, reservation: Reservation) -> None:
        with self._lock:
            if any(row.blocks(reservation.room, reservation.stay) for row in self._rows):
                raise ReservationOverlapError("Confirmed reservation overlaps an existing booking")
            self._rows.append(reservation)

    def get_idempotency(self, key: str) -> tuple[str, str | None] | None:
        with self._lock:
            return self._idempotency.get(key)

    def save_idempotent(
        self, reservation: Reservation, key: str, request_hash: str
    ) -> tuple[bool, str, str | None]:
        with self._lock:
            existing = self._idempotency.get(key)
            if existing is not None:
                return False, existing[0], existing[1]
            if any(row.blocks(reservation.room, reservation.stay) for row in self._rows):
                raise ReservationOverlapError("Confirmed reservation overlaps an existing booking")
            self._rows.append(reservation)
            self._idempotency[key] = (request_hash, reservation.id)
            return True, request_hash, reservation.id

    def find(self, reservation_id: str) -> Reservation | None:
        with self._lock:
            return next((row for row in self._rows if row.id == reservation_id), None)

    def cancel_by_id(self, reservation_id: str) -> bool:
        with self._lock:
            reservation = next((row for row in self._rows if row.id == reservation_id), None)
            return reservation is not None and reservation.cancel()

    def count_confirmed(self, room: Room, stay: DateRange) -> int:
        with self._lock:
            return sum(
                1 for row in self._rows
                if row.status is ReservationStatus.CONFIRMED
                and row.room.number == room.number
                and row.stay.overlaps(stay)
            )

    def edit_special_request(
        self, reservation_id: str, machine_id: str, text: str, version: dict[str, int]
    ) -> tuple[str, dict[str, int]] | None:
        with self._lock:
            row = next((item for item in self._rows if item.id == reservation_id), None)
            if row is None:
                return None
            current = row.version_vector
            relation_to_current = relation(version, current)
            if relation_to_current == "before":
                return "VersionStale", dict(current)
            if relation_to_current == "concurrent":
                self.clashes.append(
                    {
                        "reservation_id": reservation_id,
                        "machine_id": machine_id,
                        "current_text": row.special_request,
                        "current_vector": dict(current),
                        "proposed_text": text,
                        "proposed_vector": dict(version),
                    }
                )
                return "EditClash", dict(current)
            updated = {
                key: max(current.get(key, 0), version.get(key, 0))
                for key in current.keys() | version.keys()
            }
            updated[machine_id] = updated.get(machine_id, 0) + 1
            row.special_request = text
            row.version_vector = updated
            return "Accepted", updated


class PostgresReservationStore:
    """PostgreSQL store; database constraints enforce non-overlapping bookings."""

    def __init__(self, dsn: str, on_query=None) -> None:
        self._dsn = dsn
        self._on_query = on_query or (lambda: None)

    @contextmanager
    def _connection(self) -> Iterator[psycopg2.extensions.connection]:
        with closing(psycopg2.connect(self._dsn)) as conn:
            with conn:
                yield conn

    def _insert_reservation(
        self, conn: psycopg2.extensions.connection, reservation: Reservation
    ) -> None:
        self._on_query()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO reservations
                    (id, guest_name, guest_email, room_number, check_in, check_out, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    reservation.id,
                    reservation.guest.name,
                    reservation.guest.email,
                    reservation.room.number,
                    reservation.stay.check_in,
                    reservation.stay.check_out,
                    reservation.status.value,
                ),
            )

    def _lock_room(self, conn: psycopg2.extensions.connection, room: Room) -> None:
        with conn.cursor() as cur:
            cur.execute("SELECT number FROM rooms WHERE number = %s FOR UPDATE", (room.number,))

    def count(self) -> int:
        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM reservations")
            return cur.fetchone()[0]

    def has_overlap(self, room: Room, stay: DateRange) -> bool:
        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT 1 FROM reservations
                WHERE room_number = %s
                  AND status IN ('Pending', 'Confirmed')
                  AND check_in < %s
                  AND check_out > %s
                LIMIT 1
                """,
                (room.number, stay.check_out, stay.check_in),
            )
            return cur.fetchone() is not None

    def room_is_in_service(self, room: Room) -> bool:
        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT in_service FROM rooms WHERE number = %s", (room.number,))
            row = cur.fetchone()
            return row is not None and row[0]

    def next_reservation_id(self) -> str:
        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT 'R' || nextval('reservation_ids')")
            return cur.fetchone()[0]

    def save(self, reservation: Reservation) -> None:
        try:
            with self._connection() as conn:
                self._lock_room(conn, reservation.room)
                self._insert_reservation(conn, reservation)
        except errors.ExclusionViolation as error:
            raise ReservationOverlapError("Confirmed reservation overlaps an existing booking") from error

    def get_idempotency(self, key: str) -> tuple[str, str | None] | None:
        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT request_hash, reservation_id FROM idempotency_keys WHERE key = %s",
                (key,),
            )
            return cur.fetchone()

    def save_idempotent(
        self, reservation: Reservation, key: str, request_hash: str
    ) -> tuple[bool, str, str | None]:
        try:
            with self._connection() as conn:
                self._lock_room(conn, reservation.room)
                self._on_query()
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO idempotency_keys (key, request_hash) VALUES (%s, %s)",
                        (key, request_hash),
                    )
                self._insert_reservation(conn, reservation)
                self._on_query()
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE idempotency_keys SET reservation_id = %s WHERE key = %s",
                        (reservation.id, key),
                    )
            return True, request_hash, reservation.id
        except errors.ExclusionViolation as error:
            raise ReservationOverlapError("Confirmed reservation overlaps an existing booking") from error
        except errors.UniqueViolation as error:
            if getattr(error.diag, "constraint_name", None) != "idempotency_keys_pkey":
                raise
            prior = self.get_idempotency(key)
            if prior is None:
                raise RuntimeError("The idempotency key conflict disappeared before it could be read") from error
            return False, prior[0], prior[1]

    def find(self, reservation_id: str) -> Reservation | None:
        from hotel_booking.rooms import Room as RoomClass

        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT r.id, r.guest_name, r.guest_email, r.room_number, rooms.type,
                       r.check_in, r.check_out, r.status, r.special_request, r.version_vector
                FROM reservations AS r
                JOIN rooms ON rooms.number = r.room_number
                WHERE r.id = %s
                """,
                (reservation_id,),
            )
            row = cur.fetchone()
        if row is None:
            return None
        reservation = Reservation(
            row[0],
            Guest(row[1], row[2]),
            RoomClass(row[3], row[4]),
            DateRange(row[5], row[6]),
        )
        reservation.status = ReservationStatus(row[7])
        reservation.special_request = row[8]
        reservation.version_vector = row[9]
        return reservation

    def cancel_by_id(self, reservation_id: str) -> bool:
        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "UPDATE reservations SET status = 'Cancelled' "
                "WHERE id = %s AND status = 'Confirmed'",
                (reservation_id,),
            )
            return cur.rowcount == 1

    def count_confirmed(self, room: Room, stay: DateRange) -> int:
        self._on_query()
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) FROM reservations
                WHERE room_number = %s
                  AND status = 'Confirmed'
                  AND check_in < %s
                  AND check_out > %s
                """,
                (room.number, stay.check_out, stay.check_in),
            )
            return cur.fetchone()[0]

    def edit_special_request(
        self, reservation_id: str, machine_id: str, text: str, version: dict[str, int]
    ) -> tuple[str, dict[str, int]] | None:
        import json

        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT special_request, version_vector
                FROM reservations WHERE id = %s FOR UPDATE
                """,
                (reservation_id,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            current_text, current = row
            relation_to_current = relation(version, current)
            if relation_to_current == "before":
                return "VersionStale", current
            if relation_to_current == "concurrent":
                cur.execute(
                    """
                    INSERT INTO clashes (
                        reservation_id, machine_id, current_text, current_vector,
                        proposed_text, proposed_vector
                    ) VALUES (%s, %s, %s, %s::jsonb, %s, %s::jsonb)
                    """,
                    (
                        reservation_id,
                        machine_id,
                        current_text,
                        json.dumps(current),
                        text,
                        json.dumps(version),
                    ),
                )
                return "EditClash", current
            updated = {
                key: max(current.get(key, 0), version.get(key, 0))
                for key in current.keys() | version.keys()
            }
            updated[machine_id] = updated.get(machine_id, 0) + 1
            cur.execute(
                """
                UPDATE reservations SET special_request = %s, version_vector = %s::jsonb
                WHERE id = %s
                """,
                (text, json.dumps(updated), reservation_id),
            )
            return "Accepted", updated
