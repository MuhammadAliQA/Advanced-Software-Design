# ADR-008: Saga across the card boundary, local transactions within the hotel

- Status: Accepted for P12c; supersedes ADR-007 for new bookings.

## Context

The card provider is an independent system and cannot participate in PostgreSQL `PREPARE TRANSACTION`. A charge that has committed cannot be rolled back by the hotel. Confirmation email delivery also crosses a process/broker boundary, and receptionist devices can edit a request while offline.

## Decision

- Create the room hold and `saga_runs` row atomically in the hotel database. `Pending` reservations block overlapping stays.
- Charge and refund through the provider with stable request IDs `c-<reservation>` and `r-<reservation>`. Each provider operation is idempotent.
- After charge, confirm the reservation and append its confirmation note to `outbox` in one hotel transaction. A relay publishes before marking the note sent; the email consumer deduplicates by note ID.
- On a later failure, release the hold and compensate with a refund. Keep a refused refund in `Stuck` for operator action; retry incomplete runs at startup.
- Compare special-request version vectors. Reject stale edits and persist both sides of concurrent edits in `clashes`.
- Keep room availability, reservation status, saga progress, special-request state, and outbox atomicity inside the hotel database. Use no distributed transaction where one local transaction is sufficient.

## Consequences

- The booking is eventually consistent across hotel and card-provider systems. The saga log and idempotent commands make retries safe, but a failed refund requires human reconciliation.
- Pending holds can temporarily reduce availability while a charge is in progress. Recovery releases or completes them.
- Outbox delivery is at least once; consumers must be idempotent. Exactly-once external email delivery is not claimed.
- Version-vector clashes are preserved, not auto-merged; the front desk chooses the final text.
- ADR-007 remains as the historical P12b 2PC experiment and runbook, not the active booking architecture.

## Alternatives considered

- Two-phase commit is unavailable at the card-provider boundary and can retain locks while participants are prepared.
- Two independent commits without a saga can leave a charge without a confirmed booking.
- Writing an email directly after commit loses the notification if the app dies between database commit and send.
- Last-write-wins special requests silently discard an offline device's edit.
