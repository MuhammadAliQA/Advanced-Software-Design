# ADR-006: serve eligible reads from an asynchronous replica

## Status
Accepted (P12)

## Context
Searches and booking pages are reads; a second PostgreSQL instance can reduce
primary load but only applies changes after the primary commits. Local lag and
replica-stop measurements are recorded in `docs/replica-lag.md`.

## Decision
Every write and every read within a write uses the primary. A cache miss for
`GET /rooms/available` and `GET /reservations/{id}` may use the replica. Each
database-backed read reports `Hotel-Read-From`. If the replica cannot connect,
retry the read on the primary. The replica is asynchronous; the primary does
not wait for it.

A successful booking (201) or cancellation (204) sets the `hotel-wrote-at`
cookie. For five seconds, reads carrying that cookie use the primary; afterward
they use the replica. The duration is configurable through
`HOTEL_READ_YOUR_WRITES_SECONDS` and should be revisited after lag measurements.
Redis hits continue to answer without a database-source header.

## Consequences
A guest sees their own recent write on the same device. Other readers may see
the replica's earlier state. A stale availability result can remain in Redis
for its 30-second TTL; the primary's exclusion constraint still rejects a
conflicting booking. If the primary is lost, writes not yet replicated can be
lost too: this read replica is not a backup or failover system.

## Rejected
- Send every read to the primary: correct but does not reduce primary load.
- Wait for replica apply on every commit: a stopped replica blocks bookings.
- Track a per-client WAL position: more precise, but requires carrying and
  checking replication positions on each read. This can replace the five-second
  approximation if measured lag makes the window unsafe.
