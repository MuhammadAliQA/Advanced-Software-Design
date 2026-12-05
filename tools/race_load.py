"""Run many independent two-guest booking races against the live API."""
from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from threading import Barrier

import httpx
import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from main import DSN

BASE_URL = os.getenv("HOTEL_API_URL", "http://localhost:5080")
PAIR_COUNT = int(os.getenv("HOTEL_RACE_PAIRS", "100"))
BATCH_SIZE = int(os.getenv("HOTEL_RACE_BATCH_SIZE", "10"))
ROOM_NUMBER = "R7"
FIRST_CHECK_IN = date(2035, 1, 1)


def book(
    client: httpx.Client,
    pair_number: int,
    guest_number: int,
    barrier: Barrier,
) -> httpx.Response:
    check_in = FIRST_CHECK_IN + timedelta(days=pair_number * 2)
    check_out = check_in + timedelta(days=1)
    body = {
        "guest_name": f"Race {pair_number}-{guest_number}",
        "guest_email": f"race-{pair_number}-{guest_number}@example.com",
        "room_number": ROOM_NUMBER,
        "check_in": check_in.isoformat(),
        "check_out": check_out.isoformat(),
    }
    barrier.wait()
    return client.post("/reservations", json=body)


def main() -> None:
    if PAIR_COUNT <= 0 or BATCH_SIZE <= 0:
        raise SystemExit("HOTEL_RACE_PAIRS and HOTEL_RACE_BATCH_SIZE must be positive")

    created_ids: list[str] = []
    failures: list[str] = []
    with httpx.Client(base_url=BASE_URL, timeout=20) as client:
        with psycopg2.connect(DSN) as conn, conn.cursor() as cursor:
            for batch_start in range(0, PAIR_COUNT, BATCH_SIZE):
                pair_numbers = range(batch_start, min(batch_start + BATCH_SIZE, PAIR_COUNT))
                jobs = []
                with ThreadPoolExecutor(max_workers=len(pair_numbers) * 2) as pool:
                    for pair_number in pair_numbers:
                        barrier = Barrier(2)
                        for guest_number in (1, 2):
                            jobs.append(
                                (
                                    pair_number,
                                    pool.submit(book, client, pair_number, guest_number, barrier),
                                )
                            )
                    responses = []
                    for pair_number, future in jobs:
                        try:
                            responses.append((pair_number, future.result()))
                        except Exception as error:
                            failures.append(f"pair {pair_number}: request failed: {error}")

                by_pair: dict[int, list[httpx.Response]] = {}
                for pair_number, response in responses:
                    by_pair.setdefault(pair_number, []).append(response)

                for pair_number in pair_numbers:
                    pair_responses = by_pair.get(pair_number, [])
                    check_in = FIRST_CHECK_IN + timedelta(days=pair_number * 2)
                    check_out = check_in + timedelta(days=1)
                    winners = [response for response in pair_responses if response.status_code == 201]
                    statuses = sorted(response.status_code for response in pair_responses)
                    if len(pair_responses) != 2 or statuses != [201, 409]:
                        failures.append(f"pair {pair_number}: expected [201, 409], got {statuses}")
                    if len(winners) == 1:
                        created_ids.append(winners[0].json()["reservation_id"])
                    cursor.execute(
                        """
                        SELECT count(*)
                        FROM reservations
                        WHERE room_number = %s
                          AND check_in = %s
                          AND check_out = %s
                          AND status = 'Confirmed'
                        """,
                        (ROOM_NUMBER, check_in, check_out),
                    )
                    confirmed = cursor.fetchone()[0]
                    if confirmed != 1:
                        failures.append(f"pair {pair_number}: expected 1 confirmed row, got {confirmed}")

        cleanup_errors = []
        for reservation_id in created_ids:
            response = client.delete(f"/reservations/{reservation_id}")
            if response.status_code != 204:
                cleanup_errors.append(f"{reservation_id}: HTTP {response.status_code}")

    if cleanup_errors:
        raise RuntimeError("Could not clean up race-test bookings: " + ", ".join(cleanup_errors))
    if failures:
        raise SystemExit("\n".join(failures))
    print(f"{PAIR_COUNT} races passed: one 201 and one 409 per pair; one confirmed row per pair.")
    print(f"Cleaned up {len(created_ids)} temporary reservations.")


if __name__ == "__main__":
    main()
