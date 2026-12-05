"""Create a concurrent burst of non-overlapping reservations for queue measurements."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = os.getenv("HOTEL_API_URL", "http://localhost:5080")
BURST_SIZE = int(os.getenv("HOTEL_BURST_SIZE", "30"))


def book(number: int) -> int:
    check_in = date(2027, 1, 1) + timedelta(days=number)
    check_out = check_in + timedelta(days=1)
    body = json.dumps(
        {
            "guest_name": f"Guest {number}",
            "guest_email": f"guest{number}@example.com",
            "room_number": "R7" if number % 2 == 0 else "R8",
            "check_in": check_in.isoformat(),
            "check_out": check_out.isoformat(),
        }
    ).encode("utf-8")
    request = Request(
        f"{BASE_URL}/reservations",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            return response.status
    except HTTPError as error:
        return error.code
    except URLError as error:
        raise RuntimeError(f"Could not reach {BASE_URL}: {error.reason}") from error


def main() -> None:
    with ThreadPoolExecutor(max_workers=BURST_SIZE) as pool:
        statuses = list(pool.map(book, range(BURST_SIZE)))
    accepted = sum(status == 201 for status in statuses)
    failed = [status for status in statuses if status != 201]
    print(f"Bookings accepted: {accepted}/{BURST_SIZE}")
    if failed:
        print(f"Non-201 responses: {failed}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
