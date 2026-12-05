"""PostgreSQL two-phase commit for a booking and its deposit."""
from __future__ import annotations

import logging
import os
import uuid
from contextlib import closing
from decimal import Decimal
from typing import Callable

import psycopg2
from psycopg2 import errors, extensions

from hotel_booking.payments import PaymentStatus, TransactionalPaymentService
from hotel_booking.payments.internal import PostgresDepositWriter
from hotel_booking.reservations.booking import ReservationCommitResult
from hotel_booking.reservations.domain import Reservation

logger = logging.getLogger(__name__)


class PostgresTwoPhaseCommitter:
    """Coordinates the hotel and payments databases without sharing connections."""

    def __init__(
        self,
        hotel_dsn: str,
        payments_dsn: str,
        crash_after_decision: bool = False,
        connect: Callable[[str], psycopg2.extensions.connection] | None = None,
        crash_hook: Callable[[], None] | None = None,
        payment_service: TransactionalPaymentService | None = None,
    ) -> None:
        self.hotel_dsn = hotel_dsn
        self.payments_dsn = payments_dsn
        self.crash_after_decision = crash_after_decision
        self._connect = connect if connect is not None else psycopg2.connect
        self._crash_hook = crash_hook
        self._payment_service = payment_service or PostgresDepositWriter()

    def commit(
        self,
        reservation: Reservation,
        deposit: Decimal,
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> ReservationCommitResult:
        token = uuid.uuid4().hex
        hotel_gid = f"p12b_hotel_{reservation.id}_{token}"
        payments_gid = f"p12b_payments_{reservation.id}_{token}"
        hotel_conn: psycopg2.extensions.connection | None = None
        payments_conn: psycopg2.extensions.connection | None = None
        payments_prepare_attempted = False
        hotel_prepare_attempted = False

        try:
            payments_conn = self._connect(self.payments_dsn)
            payment_status = self._payment_service.stage_deposit(
                payments_conn,
                reservation.id,
                reservation.guest.email,
                deposit,
            )
            if payment_status is PaymentStatus.DECLINED:
                rolled_back = self._abort(
                    None,
                    payments_conn,
                    hotel_gid,
                    payments_gid,
                    hotel_prepared=False,
                    payments_prepared=False,
                )
                return ReservationCommitResult(
                    "PaymentDeclined" if rolled_back else "RecoveryRequired"
                )
            if payment_status is not PaymentStatus.PAID:
                raise RuntimeError(f"Unknown payment status: {payment_status}")

            hotel_conn = self._connect(self.hotel_dsn)
            self._lock_room(hotel_conn, reservation)
            if idempotency_key is not None:
                self._execute(
                    hotel_conn,
                    "INSERT INTO idempotency_keys (key, request_hash) VALUES (%s, %s)",
                    (idempotency_key, request_hash),
                )
            self._insert_reservation(hotel_conn, reservation)
            if idempotency_key is not None:
                self._execute(
                    hotel_conn,
                    "UPDATE idempotency_keys SET reservation_id = %s WHERE key = %s",
                    (reservation.id, idempotency_key),
                )

            payments_prepare_attempted = True
            self._prepare(payments_conn, payments_gid)
            payments_conn.close()
            payments_conn = None
            hotel_prepare_attempted = True
            self._prepare(hotel_conn, hotel_gid)
            hotel_conn.close()
            hotel_conn = None
        except errors.ExclusionViolation:
            rolled_back = self._abort(
                hotel_conn,
                payments_conn,
                hotel_gid,
                payments_gid,
                hotel_prepare_attempted,
                payments_prepare_attempted,
            )
            return ReservationCommitResult(
                "Unavailable" if rolled_back else "RecoveryRequired"
            )
        except errors.UniqueViolation as error:
            rolled_back = self._abort(
                hotel_conn,
                payments_conn,
                hotel_gid,
                payments_gid,
                hotel_prepare_attempted,
                payments_prepare_attempted,
            )
            if not rolled_back:
                return ReservationCommitResult("RecoveryRequired", reservation.id)
            if (
                idempotency_key is not None
                and getattr(error.diag, "constraint_name", None) == "idempotency_keys_pkey"
            ):
                try:
                    prior = self._existing_idempotency(idempotency_key)
                except psycopg2.Error:
                    logger.exception("Could not resolve concurrent idempotent booking")
                    return ReservationCommitResult("CommitInDoubt", reservation.id)
                if prior is None:
                    raise RuntimeError("The idempotency key conflict disappeared before it could be read") from error
                if prior[0] != request_hash:
                    return ReservationCommitResult("IdempotencyKeyReused")
                if prior[1] is None:
                    raise RuntimeError("The stored idempotency key has no completed reservation") from error
                return ReservationCommitResult("IdempotentReplay", prior[1])
            logger.exception("A unique constraint rejected reservation %s", reservation.id)
            return ReservationCommitResult("NotBooked")
        except psycopg2.Error:
            logger.exception("A database rejected reservation %s before the commit decision", reservation.id)
            rolled_back = self._abort(
                hotel_conn,
                payments_conn,
                hotel_gid,
                payments_gid,
                hotel_prepare_attempted,
                payments_prepare_attempted,
            )
            return ReservationCommitResult(
                "NotBooked" if rolled_back else "RecoveryRequired",
                None if rolled_back else reservation.id,
            )
        finally:
            self._close(hotel_conn)
            self._close(payments_conn)

        decision = self._write_commit_decision(
            reservation.id, hotel_gid, payments_gid
        )
        if decision == "unknown":
            return ReservationCommitResult("CommitInDoubt", reservation.id)
        if decision != "commit":
            rolled_back = self._abort(
                None,
                None,
                hotel_gid,
                payments_gid,
                hotel_prepared=hotel_prepare_attempted,
                payments_prepared=payments_prepare_attempted,
            )
            return ReservationCommitResult(
                "NotBooked" if rolled_back else "RecoveryRequired",
                None if rolled_back else reservation.id,
            )

        if self.crash_after_decision:
            if self._crash_hook is not None:
                self._crash_hook()
            os._exit(86)

        hotel_committed = self._finish_prepared(self.hotel_dsn, hotel_gid, "COMMIT")
        payments_committed = self._finish_prepared(self.payments_dsn, payments_gid, "COMMIT")
        if not hotel_committed or not payments_committed:
            logger.error(
                "Commit decision for %s is durable but phase two is incomplete "
                "(hotel=%s, payments=%s)",
                reservation.id,
                hotel_committed,
                payments_committed,
            )
            return ReservationCommitResult("CommitInDoubt", reservation.id)
        return ReservationCommitResult("Committed", reservation.id)

    @staticmethod
    def _execute(
        conn: psycopg2.extensions.connection,
        statement: str,
        params: tuple[object, ...] = (),
    ) -> int:
        with conn.cursor() as cursor:
            cursor.execute(statement, params)
            return cursor.rowcount

    def _lock_room(
        self, conn: psycopg2.extensions.connection, reservation: Reservation
    ) -> None:
        self._execute(
            conn,
            "SELECT number FROM rooms WHERE number = %s FOR UPDATE",
            (reservation.room.number,),
        )

    def _insert_reservation(
        self, conn: psycopg2.extensions.connection, reservation: Reservation
    ) -> None:
        self._execute(
            conn,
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

    def _prepare(self, conn, gid: str) -> None:
        xid = extensions.adapt(gid).getquoted().decode("ascii")
        self._execute(conn, f"PREPARE TRANSACTION {xid}")

    def _write_commit_decision(
        self, reservation_id: str, hotel_gid: str, payments_gid: str
    ) -> str:
        conn: psycopg2.extensions.connection | None = None
        try:
            conn = self._connect(self.hotel_dsn)
            self._execute(
                conn,
                """
                INSERT INTO decisions (reservation_id, decision, hotel_gid, payments_gid)
                VALUES (%s, 'commit', %s, %s)
                """,
                (reservation_id, hotel_gid, payments_gid),
            )
            conn.commit()
            return "commit"
        except psycopg2.Error:
            logger.exception("Could not confirm commit decision for %s", reservation_id)
            try:
                decision = self._read_decision(reservation_id)
            except psycopg2.Error:
                logger.exception("Decision state for %s is unknown", reservation_id)
                return "unknown"
            return decision or "abort"
        finally:
            self._close(conn)

    def _read_decision(self, reservation_id: str) -> str | None:
        with closing(self._connect(self.hotel_dsn)) as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT decision FROM decisions WHERE reservation_id = %s",
                (reservation_id,),
            )
            row = cursor.fetchone()
            return None if row is None else row[0]

    def _existing_idempotency(self, key: str) -> tuple[str, str | None] | None:
        with closing(self._connect(self.hotel_dsn)) as conn, conn.cursor() as cursor:
            cursor.execute(
                "SELECT request_hash, reservation_id FROM idempotency_keys WHERE key = %s",
                (key,),
            )
            return cursor.fetchone()

    def _finish_prepared(self, dsn: str, gid: str, command: str) -> bool:
        conn: psycopg2.extensions.connection | None = None
        try:
            conn = self._connect(dsn)
            conn.autocommit = True
            xid = extensions.adapt(gid).getquoted().decode("ascii")
            self._execute(conn, f"{command} PREPARED {xid}")
            return True
        except errors.UndefinedObject:
            if command == "ROLLBACK":
                return True
            logger.exception("Prepared transaction %s does not exist", gid)
            return False
        except psycopg2.Error:
            logger.exception("Could not %s PREPARED %s", command, gid)
            return False
        finally:
            self._close(conn)

    def _abort(
        self,
        hotel_conn: psycopg2.extensions.connection | None,
        payments_conn: psycopg2.extensions.connection | None,
        hotel_gid: str,
        payments_gid: str,
        hotel_prepared: bool,
        payments_prepared: bool,
    ) -> bool:
        success = self._rollback_connections(hotel_conn, payments_conn)
        if hotel_prepared:
            success = self._finish_prepared(self.hotel_dsn, hotel_gid, "ROLLBACK") and success
        if payments_prepared:
            success = self._finish_prepared(self.payments_dsn, payments_gid, "ROLLBACK") and success
        if not success:
            logger.error(
                "Abort cleanup is incomplete for hotel=%s payments=%s; operator recovery is required",
                hotel_gid,
                payments_gid,
            )
        return success

    @staticmethod
    def _rollback_connections(
        *connections: psycopg2.extensions.connection | None,
    ) -> bool:
        success = True
        for conn in connections:
            if conn is None:
                continue
            try:
                conn.rollback()
            except psycopg2.Error:
                logger.exception("Could not roll back an open participant transaction")
                success = False
        return success

    @staticmethod
    def _close(conn: psycopg2.extensions.connection | None) -> None:
        if conn is None:
            return
        try:
            conn.close()
        except psycopg2.Error:
            logger.exception("Could not close a database connection")
