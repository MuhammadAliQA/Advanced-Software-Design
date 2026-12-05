# ADR-003: enforce room availability in PostgreSQL

## Status
Accepted (P09)

## Context
The availability check followed by an insert is a read-then-write race. Two app
instances can both check an empty room/date range and both accept the booking.
A process-local lock cannot protect requests handled by another instance.

## Decision
Use the PostgreSQL `reservations_no_overlap` GiST exclusion constraint over room
number and the half-open date range, restricted to `Confirmed` rows. The
application keeps its pre-check for a friendly 409 and maps SQLSTATE `23P01`
from the final insert to the same `Unavailable` result. Reservation IDs come
from the database sequence so concurrent requests cannot collide on `R101`.
Before inserting, the store also locks the room row with `SELECT ... FOR UPDATE`.
This serializes the application's writes to one room, avoiding avoidable
exclusion-index deadlocks; the exclusion constraint remains the invariant and
still protects direct writes that bypass the store.

## Consequences
Every write path, including a direct store insert, is protected. A racing
application request waits for the room lock, then receives the friendly conflict.
Different rooms can still be booked concurrently.
`btree_gist` is a PostgreSQL extension required by the constraint.

## Rejected
- An in-process lock: does not coordinate separate app processes.
- `SELECT ... FOR UPDATE` on existing reservations: an empty result has no row
  to lock.
- Optimistic version checks: require retry logic and still do not express the
  invariant as directly as the database constraint.
