from __future__ import annotations

from contextlib import closing
from decimal import Decimal

import psycopg2

from hotel_booking.payments import CardCompany, PaymentStatus, TransactionalPaymentService


class SimulatedPaymentService:
    """Simulyatsiya: karta va tarmoq yo'q. Musbat summa — Paid; boshqa — Declined."""

    def take_deposit(self, reservation_id: str, amount: Decimal) -> PaymentStatus:
        return PaymentStatus.PAID if amount > 0 else PaymentStatus.DECLINED


class PostgresDepositWriter(TransactionalPaymentService):
    """Writes a deposit into a caller-owned transaction without committing it."""

    def stage_deposit(
        self,
        connection: psycopg2.extensions.connection,
        reservation_id: str,
        guest_email: str,
        amount: Decimal,
    ) -> PaymentStatus:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE accounts
                SET balance = balance - %s
                WHERE guest_email = %s AND balance >= %s
                RETURNING guest_email
                """,
                (amount, guest_email, amount),
            )
            if cursor.fetchone() is None:
                return PaymentStatus.DECLINED
            cursor.execute(
                """
                INSERT INTO payments (reservation_id, guest_email, amount)
                VALUES (%s, %s, %s)
                """,
                (reservation_id, guest_email, amount),
            )
        return PaymentStatus.PAID


class PostgresCardCompany(CardCompany):
    """A separate database simulating a card provider with durable request IDs."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def charge(
        self, request_id: str, reservation_id: str, guest_email: str, amount: Decimal
    ) -> PaymentStatus:
        with closing(psycopg2.connect(self._dsn)) as conn, conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (reservation_id,))
            cur.execute(
                "SELECT status FROM charges WHERE request_id = %s",
                (request_id,),
            )
            existing = cur.fetchone()
            if existing is not None:
                return PaymentStatus(existing[0])
            cur.execute(
                "SELECT status FROM refunds WHERE request_id = %s",
                (f"r-{reservation_id}",),
            )
            refund = cur.fetchone()
            if refund is not None and refund[0] == PaymentStatus.REFUNDED.value:
                cur.execute(
                    """
                    INSERT INTO charges (request_id, reservation_id, guest_email, amount, status)
                    VALUES (%s, %s, %s, %s, 'Declined')
                    """,
                    (request_id, reservation_id, guest_email, amount),
                )
                return PaymentStatus.DECLINED
            cur.execute(
                """
                INSERT INTO charges (request_id, reservation_id, guest_email, amount, status)
                VALUES (%s, %s, %s, %s, 'Declined')
                """,
                (request_id, reservation_id, guest_email, amount),
            )

            cur.execute(
                """
                UPDATE accounts SET balance = balance - %s
                WHERE guest_email = %s AND balance >= %s AND closed = FALSE
                RETURNING guest_email
                """,
                (amount, guest_email, amount),
            )
            paid = cur.fetchone() is not None
            status = PaymentStatus.PAID if paid else PaymentStatus.DECLINED
            cur.execute("UPDATE charges SET status = %s WHERE request_id = %s", (status.value, request_id))
            return status

    def refund(self, request_id: str, reservation_id: str, amount: Decimal) -> PaymentStatus:
        with closing(psycopg2.connect(self._dsn)) as conn, conn, conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (reservation_id,))
            cur.execute(
                "SELECT status FROM refunds WHERE request_id = %s",
                (request_id,),
            )
            existing = cur.fetchone()
            if existing is not None and existing[0] == PaymentStatus.REFUNDED.value:
                return PaymentStatus(existing[0])
            if existing is None:
                cur.execute(
                    """
                    INSERT INTO refunds (request_id, reservation_id, amount, status)
                    VALUES (%s, %s, %s, 'Declined')
                    """,
                    (request_id, reservation_id, amount),
                )
            cur.execute(
                "SELECT guest_email FROM charges WHERE request_id = %s AND status = 'Paid'",
                (f"c-{reservation_id}",),
            )
            charge = cur.fetchone()
            if charge is None:
                cur.execute(
                    "UPDATE refunds SET status = 'Refunded' WHERE request_id = %s",
                    (request_id,),
                )
                return PaymentStatus.REFUNDED
            cur.execute(
                """
                UPDATE accounts SET balance = balance + %s
                WHERE guest_email = %s AND closed = FALSE
                RETURNING guest_email
                """,
                (amount, charge[0]),
            )
            refunded = cur.fetchone() is not None
            status = PaymentStatus.REFUNDED if refunded else PaymentStatus.DECLINED
            cur.execute("UPDATE refunds SET status = %s WHERE request_id = %s", (status.value, request_id))
            return status
