from __future__ import annotations

import logging
import os
from contextlib import closing
from decimal import Decimal
from typing import Callable

import psycopg2
from psycopg2 import errors

from hotel_booking.payments import CardCompany, PaymentStatus
from hotel_booking.notifications.outbox import PostgresOutboxNotificationSender
from hotel_booking.reservations.booking import ReservationCommitResult
from hotel_booking.reservations.domain import Reservation

logger = logging.getLogger(__name__)


class PostgresBookingSaga:
    """Coordinates a hotel hold, an independent card charge, and compensation."""

    def __init__(
        self,
        hotel_dsn: str,
        card_company: CardCompany,
        *,
        crash_after_charge: bool = False,
        crash_hook: Callable[[], None] | None = None,
        connect: Callable[[str], psycopg2.extensions.connection] | None = None,
    ) -> None:
        self.hotel_dsn = hotel_dsn
        self.card_company = card_company
        self.crash_after_charge = crash_after_charge
        self._crash_hook = crash_hook
        self._connect = connect or psycopg2.connect

    def commit(
        self,
        reservation: Reservation,
        deposit: Decimal,
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> ReservationCommitResult:
        try:
            held = self._hold(reservation, deposit, idempotency_key, request_hash)
        except errors.ExclusionViolation:
            return ReservationCommitResult("Unavailable")
        except errors.UniqueViolation as error:
            if (
                idempotency_key is not None
                and getattr(error.diag, "constraint_name", None) == "idempotency_keys_pkey"
            ):
                return self._replay(idempotency_key, request_hash)
            logger.exception("A unique constraint rejected reservation %s", reservation.id)
            return ReservationCommitResult("NotBooked")
        except psycopg2.Error:
            logger.exception("Could not create saga hold for %s", reservation.id)
            return ReservationCommitResult("NotBooked")

        if held.outcome != "Held":
            return held
        if idempotency_key is not None and held.reservation_id != reservation.id:
            reservation.id = held.reservation_id
        return self._resume(held.reservation_id or reservation.id)

    def recover(self) -> None:
        """Resume unfinished sagas after startup; idempotent card request IDs make this safe."""
        with closing(self._connect(self.hotel_dsn)) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT reservation_id FROM saga_runs
                WHERE status IN ('Held', 'Charged', 'Compensating', 'Stuck')
                ORDER BY updated_at, reservation_id
                """
            )
            reservation_ids = [row[0] for row in cur.fetchall()]
        for reservation_id in reservation_ids:
            try:
                self._resume(reservation_id)
            except psycopg2.Error:
                logger.exception("Saga recovery failed for %s; it remains durable for retry", reservation_id)

    def stuck_runs(self) -> list[dict[str, str]]:
        with closing(self._connect(self.hotel_dsn)) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.reservation_id, s.status, COALESCE(s.detail, '')
                FROM saga_runs AS s
                WHERE s.status = 'Stuck'
                ORDER BY s.updated_at, s.reservation_id
                """
            )
            return [
                {"reservation_id": row[0], "status": row[1], "detail": row[2]}
                for row in cur.fetchall()
            ]

    def _hold(
        self,
        reservation: Reservation,
        amount: Decimal,
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> ReservationCommitResult:
        with closing(self._connect(self.hotel_dsn)) as conn, conn:
            with conn.cursor() as cur:
                cur.execute("SELECT in_service FROM rooms WHERE number = %s FOR UPDATE",
                            (reservation.room.number,))
                room = cur.fetchone()
                if room is None or not room[0]:
                    return ReservationCommitResult("Unavailable")
                if idempotency_key is not None:
                    cur.execute(
                        "INSERT INTO idempotency_keys (key, request_hash) VALUES (%s, %s)",
                        (idempotency_key, request_hash),
                    )
                cur.execute(
                    """
                    INSERT INTO reservations
                        (id, guest_name, guest_email, room_number, check_in, check_out, status)
                    VALUES (%s, %s, %s, %s, %s, %s, 'Pending')
                    """,
                    (
                        reservation.id,
                        reservation.guest.name,
                        reservation.guest.email,
                        reservation.room.number,
                        reservation.stay.check_in,
                        reservation.stay.check_out,
                    ),
                )
                cur.execute(
                    "INSERT INTO saga_runs (reservation_id, status, amount) VALUES (%s, 'Held', %s)",
                    (reservation.id, amount),
                )
                if idempotency_key is not None:
                    cur.execute(
                        "UPDATE idempotency_keys SET reservation_id = %s WHERE key = %s",
                        (reservation.id, idempotency_key),
                    )
        return ReservationCommitResult("Held", reservation.id)

    def _replay(self, key: str, request_hash: str | None) -> ReservationCommitResult:
        with closing(self._connect(self.hotel_dsn)) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT i.request_hash, i.reservation_id, s.status
                FROM idempotency_keys AS i
                LEFT JOIN saga_runs AS s ON s.reservation_id = i.reservation_id
                WHERE i.key = %s
                """,
                (key,),
            )
            row = cur.fetchone()
        if row is None:
            raise RuntimeError("The idempotency key conflict disappeared before it could be read")
        if row[0] != request_hash:
            return ReservationCommitResult("IdempotencyKeyReused")
        if row[1] is None:
            raise RuntimeError("The stored idempotency key has no reservation")
        if row[2] in ("Held", "Charged", "Compensating"):
            return self._resume(row[1])
        if row[2] == "Completed":
            return ReservationCommitResult("IdempotentReplay", row[1])
        if row[2] == "Stuck":
            return ReservationCommitResult("RefundStuck", row[1])
        return ReservationCommitResult("PaymentDeclined", row[1])

    def _resume(self, reservation_id: str) -> ReservationCommitResult:
        with closing(self._connect(self.hotel_dsn)) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.status, s.amount, r.guest_email
                FROM saga_runs AS s
                JOIN reservations AS r ON r.id = s.reservation_id
                WHERE s.reservation_id = %s
                """,
                (reservation_id,),
            )
            row = cur.fetchone()
        if row is None:
            raise RuntimeError(f"Saga {reservation_id} does not exist")
        status, amount, guest_email = row
        amount = Decimal(amount)

        if status == "Held":
            try:
                payment = self.card_company.charge(
                    f"c-{reservation_id}", reservation_id, guest_email, amount
                )
            except psycopg2.Error:
                logger.exception("Charge outcome for %s is unknown; releasing hold and compensating", reservation_id)
                if not self._begin_compensation(reservation_id, "Card charge outcome was unknown"):
                    return self._current_result(reservation_id)
                return self._compensate(reservation_id, amount)
            if payment is PaymentStatus.DECLINED:
                self._release(reservation_id, "Compensated", "Card charge declined")
                return ReservationCommitResult("PaymentDeclined", reservation_id)
            if payment is not PaymentStatus.PAID:
                raise RuntimeError(f"Unknown card charge status: {payment}")
            if self.crash_after_charge:
                if self._crash_hook is not None:
                    self._crash_hook()
                os._exit(87)
            with closing(self._connect(self.hotel_dsn)) as conn, conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE saga_runs SET status = 'Charged', updated_at = now()
                        WHERE reservation_id = %s AND status = 'Held'
                        """,
                        (reservation_id,),
                    )
            status = "Charged"

        if status == "Charged":
            can_confirm = False
            already_completed = False
            with closing(self._connect(self.hotel_dsn)) as conn, conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT r.status, rooms.in_service, s.status
                        FROM reservations AS r
                        JOIN rooms ON rooms.number = r.room_number
                        JOIN saga_runs AS s ON s.reservation_id = r.id
                        WHERE r.id = %s
                        FOR UPDATE OF r, rooms
                        """,
                        (reservation_id,),
                    )
                    current = cur.fetchone()
                    already_completed = (
                        current is not None
                        and current[0] == "Confirmed"
                        and current[2] == "Completed"
                    )
                    can_confirm = current is not None and current[:2] == ("Pending", True)
                    if can_confirm:
                        cur.execute(
                            """
                            UPDATE reservations SET status = 'Confirmed'
                            WHERE id = %s AND status = 'Pending'
                            RETURNING id, guest_name, guest_email, room_number, check_in, check_out
                            """,
                            (reservation_id,),
                        )
                        confirmed = cur.fetchone()
                        if confirmed is not None:
                            payload = {
                                "reservation_id": confirmed[0],
                                "guest_name": confirmed[1],
                                "guest_email": confirmed[2],
                                "room_number": confirmed[3],
                                "check_in": confirmed[4].isoformat(),
                                "check_out": confirmed[5].isoformat(),
                            }
                            PostgresOutboxNotificationSender.stage_confirmation(
                                cur, reservation_id, payload
                            )
                            cur.execute(
                                """
                                UPDATE saga_runs SET status = 'Completed', detail = NULL, updated_at = now()
                                WHERE reservation_id = %s AND status = 'Charged'
                                """,
                                (reservation_id,),
                            )
                        else:
                            can_confirm = False
            if not can_confirm:
                if already_completed:
                    return ReservationCommitResult("IdempotentReplay", reservation_id)
                if not self._begin_compensation(
                    reservation_id, "Room could not be confirmed after charge"
                ):
                    return self._current_result(reservation_id)
                return self._compensate(reservation_id, amount)
            return ReservationCommitResult("Committed", reservation_id)

        if status == "Stuck":
            with closing(self._connect(self.hotel_dsn)) as conn, conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE saga_runs SET status = 'Compensating', updated_at = now()
                        WHERE reservation_id = %s AND status = 'Stuck'
                        """,
                        (reservation_id,),
                    )
            status = "Compensating"

        if status == "Compensating":
            return self._compensate(reservation_id, amount)
        if status == "Completed":
            return ReservationCommitResult("IdempotentReplay", reservation_id)
        return ReservationCommitResult("PaymentDeclined", reservation_id)

    def _begin_compensation(self, reservation_id: str, detail: str) -> bool:
        with closing(self._connect(self.hotel_dsn)) as conn, conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT r.status, s.status
                    FROM reservations AS r
                    JOIN saga_runs AS s ON s.reservation_id = r.id
                    WHERE r.id = %s
                    FOR UPDATE OF r, s
                    """,
                    (reservation_id,),
                )
                current = cur.fetchone()
                if (
                    current is None
                    or current[0] != "Pending"
                    or current[1] not in ("Held", "Charged")
                ):
                    return False
                cur.execute(
                    """
                    UPDATE reservations SET status = 'Cancelled'
                    WHERE id = %s AND status = 'Pending'
                    """,
                    (reservation_id,),
                )
                cur.execute(
                    """
                    UPDATE saga_runs SET status = 'Compensating', detail = %s, updated_at = now()
                    WHERE reservation_id = %s AND status IN ('Held', 'Charged')
                    """,
                    (detail, reservation_id),
                )
                return cur.rowcount == 1

    def _current_result(self, reservation_id: str) -> ReservationCommitResult:
        with closing(self._connect(self.hotel_dsn)) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT status FROM saga_runs WHERE reservation_id = %s",
                (reservation_id,),
            )
            row = cur.fetchone()
        if row is None:
            raise RuntimeError(f"Saga {reservation_id} disappeared")
        if row[0] == "Completed":
            return ReservationCommitResult("IdempotentReplay", reservation_id)
        if row[0] == "Stuck":
            return ReservationCommitResult("RefundStuck", reservation_id)
        if row[0] == "Compensated":
            return ReservationCommitResult("PaymentDeclined", reservation_id)
        return ReservationCommitResult("RecoveryRequired", reservation_id)

    def _release(self, reservation_id: str, state: str, detail: str) -> None:
        with closing(self._connect(self.hotel_dsn)) as conn, conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE reservations SET status = 'Cancelled' WHERE id = %s AND status = 'Pending'",
                    (reservation_id,),
                )
                cur.execute(
                    """
                    UPDATE saga_runs SET status = %s, detail = %s, updated_at = now()
                    WHERE reservation_id = %s AND status = 'Held'
                    """,
                    (state, detail, reservation_id),
                )

    def _compensate(self, reservation_id: str, amount: Decimal) -> ReservationCommitResult:
        try:
            refunded = self.card_company.refund(
                f"r-{reservation_id}", reservation_id, amount
            )
        except psycopg2.Error:
            logger.exception("Refund for %s failed; saga remains in the recovery in-tray", reservation_id)
            return ReservationCommitResult("RecoveryRequired", reservation_id)
        if refunded is PaymentStatus.REFUNDED:
            with closing(self._connect(self.hotel_dsn)) as conn, conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE saga_runs SET status = 'Compensated', detail = NULL, updated_at = now()
                        WHERE reservation_id = %s AND status = 'Compensating'
                        """,
                        (reservation_id,),
                    )
            return ReservationCommitResult("PaymentDeclined", reservation_id)
        if refunded is not PaymentStatus.DECLINED:
            raise RuntimeError(f"Unknown refund status: {refunded}")
        with closing(self._connect(self.hotel_dsn)) as conn, conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE saga_runs SET status = 'Stuck', detail = 'Card company refused refund',
                        updated_at = now()
                    WHERE reservation_id = %s AND status = 'Compensating'
                    """,
                    (reservation_id,),
                )
        return ReservationCommitResult("RefundStuck", reservation_id)
