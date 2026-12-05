# P12c — Saga trace

## Step 1 · Hold, charge, confirm

For Maya's R7 stay from 12 to 14 November, the app calculates 240 EUR. It first writes a `Pending` reservation and `saga_runs.status='Held'` in one hotel transaction. Pending reservations participate in the overlap exclusion constraint. The card-company database then charges with request ID `c-R101`; the provider commits independently and does not hold a transaction open for the hotel. Finally, one hotel transaction changes the reservation to `Confirmed`, changes the saga to `Completed`, and inserts the confirmation into `outbox`. A declined charge releases the room and records `Compensated`.

The card provider is simulated by the `payments` PostgreSQL service. The account balance is updated only once for a charge request ID, so retrying the saga after an ambiguous response does not double-charge.

The opt-in PostgreSQL/Redis integration tests cover successful saga replay, a declined charge, crash recovery, refused-refund recovery, and outbox publish failure/duplicate delivery. With the Compose services running on the project's 5434, 5435 and 6380 ports:

```powershell
$env:HOTEL_P12C_TESTS = "1"
python -m pytest -q test_p12c_integration.py
Remove-Item Env:HOTEL_P12C_TESTS
```

The integration fixture creates a temporary payment account and reservations, then refunds and removes its records. It never drops or resets database volumes.

## Step 2 · Recovery and compensation

Set `HOTEL_SAGA_CRASH_AFTER_CHARGE=1` and start the app, then submit a booking. The process exits after the card charge but before the hotel records `Charged`. Restart normally: startup recovery sees the durable `Held` row, retries `c-<reservation>` idempotently, and completes confirmation/outbox. `HOTEL_SAGA_CRASH_AFTER_CHARGE` is a crash-lab switch; unset it after the experiment.

When a room is taken out of service after charge but before confirmation, the app releases the `Pending` hold and writes `Compensating`; it then requests refund `r-<reservation>`. To demonstrate a refused refund, after the crash switch stops the app, mark the held room out of service and Maya's account closed before recovery:

```sql
UPDATE rooms SET in_service = FALSE WHERE number = 'R7';
UPDATE accounts SET closed = TRUE WHERE guest_email = 'maya@example.com';
```

On restart, recovery sees the room cannot be confirmed, releases the hold, and attempts the refund. The card company refuses it because Maya's account is closed; the saga becomes `Stuck` and appears at `GET /sagas/stuck`. After operator review, restore the room, reopen the account, and restart the app:

```sql
UPDATE rooms SET in_service = TRUE WHERE number = 'R7';
UPDATE accounts SET closed = FALSE WHERE guest_email = 'maya@example.com';
```

The stable refund request ID prevents a second balance credit. Never delete or reset a `Stuck` row before reconciling the card provider's charge and refund records.

## Existing volumes

The application applies `db/migrate_p12c.sql` and `db/migrate_payments_p12c.sql` idempotently at startup. The same SQL files are mounted into Compose init for new volumes. Preserve the existing hotel, replica, and payments volumes; no destructive reset is required.
