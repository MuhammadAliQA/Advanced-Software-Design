# Notification queue experiment (P10)

The API hands accepted confirmation messages to one worker and a bounded queue
with capacity 10 (`HOTEL_QUEUE_CAPACITY`). The worker uses
`HOTEL_EMAIL_SECONDS` to simulate a slow email service.

Run the app with `HOTEL_EMAIL_SECONDS=1`, execute `python tools/burst.py`, then
read `GET /stats`. Every booking should still return 201. The queue's four
counters report messages accepted, rejected due to a full queue, completed, and
waiting. The exact accepted/rejected split depends on scheduling and is recorded
by the live `/stats` response rather than asserted here as a measurement.

| Mode | Queue limit | Booking behavior | Email delivery |
| --- | ---: | --- | --- |
| Unbounded | None | Request does not wait | Memory use can grow without limit |
| Bounded (selected) | 10 by default | Request does not wait; full queue increments rejected | Rejected email is not delivered |

The bounded queue drains on a clean shutdown. It is in memory, not a durable
outbox: a process crash can lose queued confirmations. A future durable worker
would be needed for guaranteed delivery.

## Local burst result (2026-12-05)

With `HOTEL_QUEUE_CAPACITY=1`, `HOTEL_EMAIL_SECONDS=0.25`, and a 30-request
`tools/burst.py` run against PostgreSQL 18, all 30 bookings returned 201.
The isolated `/stats` counters were 2 notifications accepted, 28 rejected,
2 completed, and 0 queued. The 30 temporary bookings were cancelled after
the measurement.
