from __future__ import annotations

import os
import uuid
from contextlib import closing
from datetime import date
from decimal import Decimal

import psycopg2
import pytest
import redis

from hotel_booking.notifications.broker import RedisStreamBroker
from hotel_booking.notifications.email_service import DurableEmailService
from hotel_booking.notifications.internal import EmailNotificationSender
from hotel_booking.notifications.relay import OutboxRelay
from hotel_booking.payments import PaymentStatus
from hotel_booking.payments.internal import PostgresCardCompany
from hotel_booking.reservations import BookingService, DateRange, Guest, Reservation
from hotel_booking.reservations.internal import PostgresReservationStore
from hotel_booking.rooms import Room
from hotel_booking.saga import PostgresBookingSaga
from hotel_booking.schema import apply_p12c_migrations

pytestmark = pytest.mark.skipif(
    os.getenv("HOTEL_P12C_TESTS") != "1",
    reason="Set HOTEL_P12C_TESTS=1 to run tests against the local P12c Docker services",
)

HOTEL_DSN = os.getenv(
    "HOTEL_P12C_TEST_DATABASE_DSN",
    "host=localhost port=5432 dbname=hotel user=hotel password=hotel",
)
PAYMENTS_DSN = os.getenv(
    "HOTEL_P12C_TEST_PAYMENTS_DSN",
    "host=localhost port=5434 dbname=payments user=hotel password=hotel",
)
BROKER_URL = os.getenv("HOTEL_P12C_TEST_BROKER_URL", "redis://localhost:6380/0")


@pytest.fixture
def p12c_services():
    token = uuid.uuid4().hex
    email = f"p12c-test-{token}@example.com"
    stream = f"p12c-test-notes-{token}"
    broker_client = redis.Redis.from_url(BROKER_URL, decode_responses=True)
    try:
        broker_client.ping()
        apply_p12c_migrations(HOTEL_DSN, PAYMENTS_DSN)
        with closing(psycopg2.connect(PAYMENTS_DSN)) as conn, conn, conn.cursor() as cur:
            cur.execute("INSERT INTO accounts (guest_email, balance) VALUES (%s, 500)", (email,))
    except (psycopg2.Error, redis.RedisError) as error:
        broker_client.close()
        pytest.skip(f"P12c integration services are unavailable: {error}")

    card = PostgresCardCompany(PAYMENTS_DSN)
    broker = RedisStreamBroker(broker_client, stream=stream)
    reservation_ids: list[str] = []
    room_numbers = {"R7", "R8"}

    def new_reservation(room_number: str = "R8") -> Reservation:
        with closing(psycopg2.connect(HOTEL_DSN)) as conn, conn.cursor() as cur:
            cur.execute("SELECT 'R' || nextval('reservation_ids')")
            reservation_id = cur.fetchone()[0]
        reservation_ids.append(reservation_id)
        stay = DateRange(date(2090, 1, 1), date(2090, 1, 2))
        return Reservation(
            reservation_id,
            Guest("P12c Integration", email),
            Room(room_number, "Test"),
            stay,
        )

    try:
        yield {
            "email": email,
            "hotel_dsn": HOTEL_DSN,
            "payments_dsn": PAYMENTS_DSN,
            "card": card,
            "broker": broker,
            "stream": stream,
            "new_reservation": new_reservation,
        }
    finally:
        with closing(psycopg2.connect(PAYMENTS_DSN)) as conn, conn, conn.cursor() as cur:
            cur.execute("UPDATE accounts SET closed = FALSE WHERE guest_email = %s", (email,))
        with closing(psycopg2.connect(HOTEL_DSN)) as conn, conn, conn.cursor() as cur:
            for room_number in room_numbers:
                cur.execute("UPDATE rooms SET in_service = TRUE WHERE number = %s", (room_number,))

        for reservation_id in reservation_ids:
            with closing(psycopg2.connect(HOTEL_DSN)) as conn, conn.cursor() as cur:
                cur.execute("SELECT amount FROM saga_runs WHERE reservation_id = %s", (reservation_id,))
                row = cur.fetchone()
            if row is not None:
                card.refund(f"r-{reservation_id}", reservation_id, Decimal(row[0]))

        with closing(psycopg2.connect(HOTEL_DSN)) as conn, conn, conn.cursor() as cur:
            cur.execute(
                "DELETE FROM clashes WHERE reservation_id = ANY(%s)",
                (reservation_ids,),
            )
            cur.execute(
                """
                DELETE FROM emails
                WHERE note_id IN (SELECT id FROM outbox WHERE reservation_id = ANY(%s))
                """,
                (reservation_ids,),
            )
            cur.execute("DELETE FROM outbox WHERE reservation_id = ANY(%s)", (reservation_ids,))
            cur.execute("DELETE FROM saga_runs WHERE reservation_id = ANY(%s)", (reservation_ids,))
            cur.execute("DELETE FROM idempotency_keys WHERE reservation_id = ANY(%s)", (reservation_ids,))
            cur.execute("DELETE FROM reservations WHERE id = ANY(%s)", (reservation_ids,))
        with closing(psycopg2.connect(PAYMENTS_DSN)) as conn, conn, conn.cursor() as cur:
            cur.execute("DELETE FROM refunds WHERE reservation_id = ANY(%s)", (reservation_ids,))
            cur.execute("DELETE FROM charges WHERE reservation_id = ANY(%s)", (reservation_ids,))
            cur.execute("DELETE FROM accounts WHERE guest_email = %s", (email,))
        broker_client.delete(stream)
        broker_client.close()


def _read(hotel_dsn: str, statement: str, params: tuple[object, ...]):
    with closing(psycopg2.connect(hotel_dsn)) as conn, conn.cursor() as cur:
        cur.execute(statement, params)
        return cur.fetchone()


def test_availability_excludes_rooms_out_of_service(p12c_services):
    with closing(psycopg2.connect(p12c_services["hotel_dsn"])) as conn, conn, conn.cursor() as cur:
        cur.execute("UPDATE rooms SET in_service = FALSE WHERE number = 'R7'")

    service = BookingService(
        [Room("R7", "Standard")],
        PostgresReservationStore(p12c_services["hotel_dsn"]),
        EmailNotificationSender(),
    )

    assert service.find_free_rooms(DateRange(date(2090, 1, 1), date(2090, 1, 2))) == []


def test_saga_booking_retry_charges_once_and_creates_outbox_note(p12c_services):
    reservation = p12c_services["new_reservation"]()
    saga = PostgresBookingSaga(p12c_services["hotel_dsn"], p12c_services["card"])

    first = saga.commit(reservation, Decimal("120.00"), "integration-retry", "same-body")
    retry = saga.commit(reservation, Decimal("120.00"), "integration-retry", "same-body")

    assert first.outcome == "Committed"
    assert retry.outcome == "IdempotentReplay"
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT status FROM reservations WHERE id = %s",
        (reservation.id,),
    ) == ("Confirmed",)
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT status FROM saga_runs WHERE reservation_id = %s",
        (reservation.id,),
    ) == ("Completed",)
    with closing(psycopg2.connect(p12c_services["payments_dsn"])) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM charges WHERE reservation_id = %s", (reservation.id,))
        assert cur.fetchone() == (1,)


def test_outbox_publish_failure_keeps_note_unsent_and_duplicate_is_emailed_once(
    p12c_services,
    monkeypatch,
):
    reservation = p12c_services["new_reservation"]()
    saga = PostgresBookingSaga(p12c_services["hotel_dsn"], p12c_services["card"])
    assert saga.commit(reservation, Decimal("120.00"), None, None).outcome == "Committed"

    relay = OutboxRelay(p12c_services["hotel_dsn"], p12c_services["broker"])
    original_publish = p12c_services["broker"].publish

    def unavailable(*args, **kwargs):
        raise redis.RedisError("broker unavailable")

    monkeypatch.setattr(p12c_services["broker"], "publish", unavailable)
    with pytest.raises(redis.RedisError, match="broker unavailable"):
        relay.publish_one()
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT sent FROM outbox WHERE reservation_id = %s",
        (reservation.id,),
    ) == (False,)

    monkeypatch.setattr(p12c_services["broker"], "publish", original_publish)
    assert relay.publish_one()
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT sent FROM outbox WHERE reservation_id = %s",
        (reservation.id,),
    ) == (True,)
    note_id, event, payload = _read(
        p12c_services["hotel_dsn"],
        "SELECT id, event, payload FROM outbox WHERE reservation_id = %s",
        (reservation.id,),
    )
    p12c_services["broker"].publish(note_id, event, reservation.id, payload)

    sender = EmailNotificationSender()
    email_service = DurableEmailService(
        p12c_services["hotel_dsn"],
        p12c_services["broker"],
        sender,
        consumer="integration-consumer",
    )
    assert email_service.consume_once() == 2
    assert sender.sent == [reservation.id]
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT count(*) FROM emails WHERE note_id = %s",
        (note_id,),
    ) == (1,)


def test_email_send_failure_leaves_note_retryable(p12c_services):
    reservation = p12c_services["new_reservation"]()
    saga = PostgresBookingSaga(p12c_services["hotel_dsn"], p12c_services["card"])
    assert saga.commit(reservation, Decimal("120.00"), None, None).outcome == "Committed"
    assert OutboxRelay(
        p12c_services["hotel_dsn"], p12c_services["broker"]
    ).publish_one()

    class FailOnceSender(EmailNotificationSender):
        def __init__(self):
            super().__init__()
            self.fail = True

        def send_confirmation(self, confirmation):
            if self.fail:
                self.fail = False
                raise OSError("mail service temporarily unavailable")
            super().send_confirmation(confirmation)

    sender = FailOnceSender()
    email_service = DurableEmailService(
        p12c_services["hotel_dsn"],
        p12c_services["broker"],
        sender,
        consumer="retrying-email-consumer",
    )
    with pytest.raises(OSError, match="temporarily unavailable"):
        email_service.consume_once()
    note_id = _read(
        p12c_services["hotel_dsn"],
        "SELECT id FROM outbox WHERE reservation_id = %s",
        (reservation.id,),
    )[0]
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT count(*) FROM emails WHERE note_id = %s",
        (note_id,),
    ) == (0,)

    assert email_service.consume_once() == 1
    assert sender.sent == [reservation.id]
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT sent_at IS NOT NULL FROM emails WHERE note_id = %s",
        (note_id,),
    ) == (True,)


def test_startup_recovery_finishes_charge_committed_before_process_crash(p12c_services):
    reservation = p12c_services["new_reservation"]()

    def crash_after_provider_commit():
        raise RuntimeError("simulated process crash")

    crashed_saga = PostgresBookingSaga(
        p12c_services["hotel_dsn"],
        p12c_services["card"],
        crash_after_charge=True,
        crash_hook=crash_after_provider_commit,
    )
    with pytest.raises(RuntimeError, match="simulated process crash"):
        crashed_saga.commit(reservation, Decimal("120.00"), None, None)

    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT status FROM saga_runs WHERE reservation_id = %s",
        (reservation.id,),
    ) == ("Held",)
    PostgresBookingSaga(p12c_services["hotel_dsn"], p12c_services["card"]).recover()

    assert _read(
        p12c_services["hotel_dsn"],
        """
        SELECT r.status, s.status, o.sent
        FROM reservations AS r
        JOIN saga_runs AS s ON s.reservation_id = r.id
        JOIN outbox AS o ON o.reservation_id = r.id
        WHERE r.id = %s
        """,
        (reservation.id,),
    ) == ("Confirmed", "Completed", False)
    with closing(psycopg2.connect(p12c_services["payments_dsn"])) as conn, conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM charges WHERE reservation_id = %s", (reservation.id,))
        assert cur.fetchone() == (1,)


def test_refund_refusal_stays_in_tray_then_recovery_compensates(p12c_services):
    reservation = p12c_services["new_reservation"]("R8")

    class RefusedRefundAfterRoomFailure:
        def charge(self, *args):
            result = p12c_services["card"].charge(*args)
            with closing(psycopg2.connect(p12c_services["payments_dsn"])) as conn, conn, conn.cursor() as cur:
                cur.execute(
                    "UPDATE accounts SET closed = TRUE WHERE guest_email = %s",
                    (p12c_services["email"],),
                )
            with closing(psycopg2.connect(p12c_services["hotel_dsn"])) as conn, conn, conn.cursor() as cur:
                cur.execute("UPDATE rooms SET in_service = FALSE WHERE number = 'R8'")
            return result

        def refund(self, *args):
            return p12c_services["card"].refund(*args)

    saga = PostgresBookingSaga(
        p12c_services["hotel_dsn"], RefusedRefundAfterRoomFailure()
    )
    result = saga.commit(reservation, Decimal("120.00"), None, None)

    assert result.outcome == "RefundStuck"
    assert [item["reservation_id"] for item in saga.stuck_runs()] == [reservation.id]
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT status FROM reservations WHERE id = %s",
        (reservation.id,),
    ) == ("Cancelled",)

    with closing(psycopg2.connect(p12c_services["payments_dsn"])) as conn, conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE accounts SET closed = FALSE WHERE guest_email = %s",
            (p12c_services["email"],),
        )
    with closing(psycopg2.connect(p12c_services["hotel_dsn"])) as conn, conn, conn.cursor() as cur:
        cur.execute("UPDATE rooms SET in_service = TRUE WHERE number = 'R8'")
    saga.recover()

    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT status FROM saga_runs WHERE reservation_id = %s",
        (reservation.id,),
    ) == ("Compensated",)
    assert _read(
        p12c_services["payments_dsn"],
        "SELECT balance FROM accounts WHERE guest_email = %s",
        (p12c_services["email"],),
    ) == (Decimal("500.00"),)
    assert saga.stuck_runs() == []


def test_declined_charge_releases_pending_room_without_outbox(p12c_services):
    with closing(psycopg2.connect(p12c_services["payments_dsn"])) as conn, conn, conn.cursor() as cur:
        cur.execute(
            "UPDATE accounts SET balance = 0 WHERE guest_email = %s",
            (p12c_services["email"],),
        )
    reservation = p12c_services["new_reservation"]()
    saga = PostgresBookingSaga(p12c_services["hotel_dsn"], p12c_services["card"])

    result = saga.commit(reservation, Decimal("120.00"), None, None)

    assert result.outcome == "PaymentDeclined"
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT r.status, s.status FROM reservations r JOIN saga_runs s ON s.reservation_id=r.id WHERE r.id=%s",
        (reservation.id,),
    ) == ("Cancelled", "Compensated")
    assert _read(
        p12c_services["hotel_dsn"],
        "SELECT count(*) FROM outbox WHERE reservation_id = %s",
        (reservation.id,),
    ) == (0,)
    assert _read(
        p12c_services["payments_dsn"],
        "SELECT balance FROM accounts WHERE guest_email = %s",
        (p12c_services["email"],),
    ) == (Decimal("0.00"),)
