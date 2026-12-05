from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg2
import pytest

from hotel_booking.notifications.internal import EmailNotificationSender
from hotel_booking.reservations import BookingService, DateRange, Guest, Reservation
from hotel_booking.reservations.booking import ReservationCommitResult
from hotel_booking.reservations.internal import InMemoryReservationStore
from hotel_booking.rooms import Room
from hotel_booking.transactions import PostgresTwoPhaseCommitter


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.rowcount = 1
        self.result = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement, params=()):
        normalized = " ".join(statement.split())
        self.connection.events.append(
            ("execute", self.connection.database, self.connection.identity, normalized)
        )
        if normalized.startswith("UPDATE accounts"):
            self.result = None if self.connection.decline else ("maya@example.com",)
        if (
            normalized.startswith("PREPARE TRANSACTION")
            and self.connection.database == "hotel"
            and self.connection.fail_hotel_prepare
        ):
            raise psycopg2.OperationalError("hotel participant refused prepare")
        if (
            normalized.startswith("COMMIT PREPARED")
            and self.connection.database == "payments"
            and self.connection.fail_payment_commit
        ):
            raise psycopg2.OperationalError("payments database unavailable")

    def fetchone(self):
        return self.result


class FakeConnection:
    def __init__(
        self,
        dsn,
        events,
        identity,
        *,
        decline=False,
        fail_payment_commit=False,
        fail_rollback=False,
        fail_hotel_prepare=False,
    ):
        self.database = "payments" if dsn == "payments" else "hotel"
        self.events = events
        self.identity = identity
        self.decline = decline
        self.fail_payment_commit = fail_payment_commit
        self.fail_rollback = fail_rollback
        self.fail_hotel_prepare = fail_hotel_prepare
        self.autocommit = False

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.events.append(("commit", self.database, self.identity, ""))

    def rollback(self):
        self.events.append(("rollback", self.database, self.identity, ""))
        if self.fail_rollback:
            raise psycopg2.OperationalError("rollback connection lost")

    def close(self):
        self.events.append(("close", self.database, self.identity, ""))


def fake_connector(
    *,
    decline=False,
    fail_payment_commit=False,
    fail_rollback=False,
    fail_hotel_prepare=False,
    payments_unavailable=False,
):
    events = []
    identities = iter(range(1, 50))

    def connect(dsn):
        if dsn == "payments" and payments_unavailable:
            raise psycopg2.OperationalError("payments database unavailable")
        return FakeConnection(
            dsn,
            events,
            next(identities),
            decline=decline,
            fail_payment_commit=fail_payment_commit,
            fail_rollback=fail_rollback,
            fail_hotel_prepare=fail_hotel_prepare,
        )

    return connect, events


def reservation():
    return Reservation(
        "R101",
        Guest("Maya", "maya@example.com"),
        Room("R7", "Standard"),
        DateRange(date(2026, 11, 12), date(2026, 11, 14)),
    )


def test_2pc_writes_durable_decision_before_either_commit_prepared():
    connect, events = fake_connector()
    result = PostgresTwoPhaseCommitter("hotel", "payments", connect=connect).commit(
        reservation(), Decimal("240.00"), None, None
    )

    assert result.outcome == "Committed"
    payment_debit_index = next(
        index for index, event in enumerate(events)
        if event[0] == "execute" and event[3].startswith("UPDATE accounts")
    )
    hotel_insert_index = next(
        index for index, event in enumerate(events)
        if event[0] == "execute" and event[3].startswith("INSERT INTO reservations")
    )
    assert payment_debit_index < hotel_insert_index
    decision_index = next(
        index for index, event in enumerate(events)
        if event[0] == "execute" and event[3].startswith("INSERT INTO decisions")
    )
    prepare_indices = [
        index for index, event in enumerate(events)
        if event[0] == "execute" and event[3].startswith("PREPARE TRANSACTION")
    ]
    decision_commit_index = next(
        index for index, event in enumerate(events)
        if index > decision_index and event[0] == "commit"
    )
    prepared_commit_indices = [
        index for index, event in enumerate(events)
        if event[0] == "execute" and event[3].startswith("COMMIT PREPARED")
    ]
    assert len(prepare_indices) == 2
    assert max(prepare_indices) < decision_index
    assert len(prepared_commit_indices) == 2
    assert decision_commit_index < min(prepared_commit_indices)


def test_insufficient_funds_rolls_back_without_preparing_either_database():
    connect, events = fake_connector(decline=True)
    result = PostgresTwoPhaseCommitter("hotel", "payments", connect=connect).commit(
        reservation(), Decimal("240.00"), None, None
    )

    assert result.outcome == "PaymentDeclined"
    assert not any(event[3].startswith("PREPARE TRANSACTION") for event in events)
    assert sum(event[0] == "rollback" for event in events) == 1


def test_failed_abort_cleanup_is_not_reported_as_a_clean_decline():
    connect, _ = fake_connector(decline=True, fail_rollback=True)
    result = PostgresTwoPhaseCommitter("hotel", "payments", connect=connect).commit(
        reservation(), Decimal("240.00"), None, None
    )

    assert result.outcome == "RecoveryRequired"


def test_payments_unavailable_does_not_prepare_hotel_booking(caplog):
    connect, events = fake_connector(payments_unavailable=True)
    result = PostgresTwoPhaseCommitter("hotel", "payments", connect=connect).commit(
        reservation(), Decimal("240.00"), None, None
    )

    assert result.outcome == "NotBooked"
    assert not any(event[3].startswith("PREPARE TRANSACTION") for event in events)


def test_phase_two_failure_is_in_doubt_and_never_rolled_back(caplog):
    connect, events = fake_connector(fail_payment_commit=True)
    result = PostgresTwoPhaseCommitter("hotel", "payments", connect=connect).commit(
        reservation(), Decimal("240.00"), None, None
    )

    assert result.outcome == "CommitInDoubt"
    assert sum(
        event[0] == "execute" and event[3].startswith("COMMIT PREPARED")
        for event in events
    ) == 2
    assert not any(
        event[0] == "execute" and event[3].startswith("ROLLBACK PREPARED")
        for event in events
    )


def test_participant_prepare_failure_aborts_already_prepared_payments():
    connect, events = fake_connector(fail_hotel_prepare=True)
    result = PostgresTwoPhaseCommitter("hotel", "payments", connect=connect).commit(
        reservation(), Decimal("240.00"), None, None
    )

    assert result.outcome == "NotBooked"
    assert any(
        event[0] == "execute"
        and event[1] == "payments"
        and event[3].startswith("ROLLBACK PREPARED")
        for event in events
    )
    assert not any(
        event[0] == "execute" and event[3].startswith("COMMIT PREPARED")
        for event in events
    )


def test_crash_switch_stops_after_decision_without_phase_two():
    connect, events = fake_connector()

    def stop_here():
        raise RuntimeError("simulated coordinator process stop")

    committer = PostgresTwoPhaseCommitter(
        "hotel",
        "payments",
        crash_after_decision=True,
        connect=connect,
        crash_hook=stop_here,
    )

    with pytest.raises(RuntimeError, match="simulated coordinator process stop"):
        committer.commit(reservation(), Decimal("240.00"), None, None)

    assert any(
        event[0] == "execute" and event[3].startswith("INSERT INTO decisions")
        for event in events
    )
    assert not any(
        event[0] == "execute" and event[3].startswith("COMMIT PREPARED")
        for event in events
    )


def test_booking_service_calculates_deposit_from_nights():
    class RecordingCommitter:
        amount = None

        def commit(self, reservation, deposit, idempotency_key, request_hash):
            self.amount = deposit
            return ReservationCommitResult("PaymentDeclined")

    committer = RecordingCommitter()
    service = BookingService(
        [Room("R7", "Standard")],
        InMemoryReservationStore(),
        EmailNotificationSender(),
        committer=committer,
    )

    result = service.reserve(
        Guest("Maya", "maya@example.com"),
        Room("R7", "Standard"),
        DateRange(date(2026, 11, 12), date(2026, 11, 14)),
    )

    assert result.outcome == "PaymentDeclined"
    assert committer.amount == Decimal("240.00")
