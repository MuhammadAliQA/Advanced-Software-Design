"""Compare separate commits with the two-phase booking coordinator."""
from __future__ import annotations

import statistics
import sys
import time
import uuid
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hotel_booking.reservations import DateRange, Guest, Reservation
from hotel_booking.rooms import Room
from hotel_booking.transactions import PostgresTwoPhaseCommitter
from main import DSN, PAYMENTS_DSN

WARMUPS = 20
ITERATIONS = 200
DEPOSIT = Decimal("120.00")


def percentile(samples: list[float], value: float) -> float:
    ordered = sorted(samples)
    index = round((len(ordered) - 1) * value)
    return ordered[index]


def make_reservation(token: str, kind: str, index: int) -> Reservation:
    reservation_id = f"B{token}_{kind}_{index}"
    day_offset = index + (WARMUPS + ITERATIONS if kind == "2pc" else 0)
    check_in = date(2099, 1, 1) + timedelta(days=day_offset)
    return Reservation(
        reservation_id,
        Guest("Benchmark", f"bench-{token}@example.com"),
        Room("R7", "Standard"),
        DateRange(check_in, check_in + timedelta(days=1)),
    )


def sequential_commit(reservation: Reservation, guest_email: str) -> None:
    with closing(psycopg2.connect(DSN)) as hotel, hotel:
        with hotel.cursor() as cursor:
            cursor.execute(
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
    with closing(psycopg2.connect(PAYMENTS_DSN)) as payments, payments:
        with payments.cursor() as cursor:
            cursor.execute(
                """
                UPDATE accounts SET balance = balance - %s
                WHERE guest_email = %s AND balance >= %s
                """,
                (DEPOSIT, guest_email, DEPOSIT),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Benchmark account has insufficient funds")
            cursor.execute(
                "INSERT INTO payments (reservation_id, guest_email, amount) VALUES (%s, %s, %s)",
                (reservation.id, guest_email, DEPOSIT),
            )


def cleanup(token: str, guest_email: str) -> None:
    pattern = f"B{token}\\_%"
    with closing(psycopg2.connect(DSN)) as hotel, hotel:
        with hotel.cursor() as cursor:
            cursor.execute("DELETE FROM decisions WHERE reservation_id LIKE %s ESCAPE '\\'", (pattern,))
            cursor.execute("DELETE FROM reservations WHERE id LIKE %s ESCAPE '\\'", (pattern,))
    with closing(psycopg2.connect(PAYMENTS_DSN)) as payments, payments:
        with payments.cursor() as cursor:
            cursor.execute("DELETE FROM payments WHERE reservation_id LIKE %s ESCAPE '\\'", (pattern,))
            cursor.execute("DELETE FROM accounts WHERE guest_email = %s", (guest_email,))


def report(label: str, samples: list[float]) -> None:
    mean = statistics.fmean(samples)
    print(
        f"{label}: n={len(samples)}, mean={mean:.3f} ms, "
        f"p50={percentile(samples, 0.50):.3f} ms, "
        f"p95={percentile(samples, 0.95):.3f} ms, "
        f"throughput={1000 / mean:.1f} bookings/s"
    )


def measure(kind: str, token: str, committer, guest_email: str) -> list[float]:
    samples = []
    for index in range(WARMUPS + ITERATIONS):
        booking = make_reservation(token, kind, index)
        started = time.perf_counter_ns()
        if kind == "2pc":
            result = committer.commit(booking, DEPOSIT, None, None)
            if result.outcome != "Committed":
                raise RuntimeError(
                    f"2PC benchmark stopped with {result.outcome}; inspect decisions and prepared transactions"
                )
        else:
            sequential_commit(booking, guest_email)
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        if index >= WARMUPS:
            samples.append(elapsed_ms)
    return samples


def main() -> None:
    token = uuid.uuid4().hex[:12]
    guest_email = f"bench-{token}@example.com"
    committer = PostgresTwoPhaseCommitter(DSN, PAYMENTS_DSN)
    uncertain = False

    try:
        with closing(psycopg2.connect(PAYMENTS_DSN)) as payments, payments:
            with payments.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO accounts (guest_email, balance) VALUES (%s, 1000000)",
                    (guest_email,),
                )
        sequential = measure("sequential", token, committer, guest_email)
        two_phase = measure("2pc", token, committer, guest_email)
    except RuntimeError as error:
        uncertain = "inspect decisions and prepared transactions" in str(error)
        raise
    finally:
        if not uncertain:
            cleanup(token, guest_email)

    print(f"Warmups per method: {WARMUPS}; measured bookings per method: {ITERATIONS}")
    report("Separate commits", sequential)
    report("Two-phase commit", two_phase)


if __name__ == "__main__":
    main()
