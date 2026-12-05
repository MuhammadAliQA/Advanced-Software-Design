# P12c — Outbox trace

## Step 1 · P12b confirmation lost on process crash

Before P12c, start the P12b application with `HOTEL_EMAIL_SECONDS=10`, POST `docs/requests/maya-r7.json`, and inspect `/stats` before stopping the app process. The P12b baseline is a committed `R101`, a successful 240 EUR deposit, and an in-memory notification count of `accepted=1, completed=0`. After a forced process stop and restart, the booking and charge remain, but the queue counters reset to zero; P12b has no durable record that an email is owed. This is the dual-write failure P12c removes.

## Step 2 · Confirmation note survives restart

P12c writes the `ReservationConfirmed` note in the same hotel transaction that changes the reservation from `Pending` to `Confirmed`. The relay selects unsent rows with `FOR UPDATE SKIP LOCKED`, executes `XADD notes`, and only then marks the row sent. If the relay stops between publish and marking, it will publish a duplicate after restart; it must never mark a note sent before Redis confirms the append.

The email consumer uses the Redis consumer group `hotel-email`. It locks the inbox row for the note ID, sends while that row is locked, and records `sent_at` in the same transaction. If sending fails, the transaction rolls back and the pending broker message is retried. A duplicate after a committed send sees `sent_at` and is acknowledged without another email. A crash after the external provider accepts the email but before the database transaction commits can still cause a duplicate; production email providers should accept an idempotency key.

For a live check, book Maya with `docs/requests/maya-r7.json`, then query:

```sql
SELECT id, event, reservation_id, sent FROM outbox ORDER BY id DESC LIMIT 5;
SELECT note_id, handled_at FROM emails ORDER BY note_id DESC LIMIT 5;
```

The confirmed reservation and note commit together. With the broker stopped, `sent` remains false and the note stays owed in PostgreSQL; restart the broker and relay to deliver it. The broker is a separate Redis 8 service with AOF and `appendfsync always`.
