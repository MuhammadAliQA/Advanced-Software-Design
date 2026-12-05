"""Send two overlapping booking requests to the running API at the same time."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


BASE_URL = os.getenv("HOTEL_API_URL", "http://localhost:5080")
barrier = Barrier(2)


def book(guest_name: str, email: str) -> tuple[str, int, str]:
    body = json.dumps(
        {
            "guest_name": guest_name,
            "guest_email": email,
            "room_number": "R7",
            "check_in": "2026-11-12",
            "check_out": "2026-11-14",
        }
    ).encode("utf-8")
    request = Request(
        f"{BASE_URL}/reservations",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    barrier.wait()
    try:
        with urlopen(request, timeout=10) as response:
            return guest_name, response.status, response.read().decode("utf-8")
    except HTTPError as error:
        return guest_name, error.code, error.read().decode("utf-8")
    except URLError as error:
        raise RuntimeError(f"Could not reach {BASE_URL}: {error.reason}") from error


def main() -> None:
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda person: book(*person),
                (("Maya", "maya@example.com"), ("Omar", "omar@example.com")),
            )
        )
    for guest_name, status, body in results:
        print(f"{guest_name}: HTTP {status} {body}")
    statuses = sorted(status for _, status, _ in results)
    if statuses != [201, 409]:
        raise SystemExit(f"Expected one 201 and one 409; received {statuses}")
    print("Exactly one booking was accepted.")


if __name__ == "__main__":
    main()
