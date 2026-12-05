# ADR-004: bounded in-process notification queue

## Status
Accepted (P10)

## Context
Sending email during a booking request makes the guest wait for an external
service after the reservation has already committed. An unbounded queue avoids
that wait but can consume all process memory during a burst.

## Decision
Use one background worker with a bounded in-memory queue (capacity 10 by
default). `HOTEL_QUEUE_CAPACITY` and `HOTEL_EMAIL_SECONDS` configure the local
experiment. Enqueue is non-blocking. When full, reject and count the
notification; do not undo or delay the booking. Publish accepted, rejected,
completed, and queued counters through `/stats`. Drain the queue during clean
shutdown.

## Consequences
Bookings answer independently of email latency. Queue saturation is observable,
but a rejected email is lost. A process crash also loses queued work because the
queue is not durable. The system does not claim delivery guarantees.

## Rejected
- Sending synchronously: couples booking latency and availability to email.
- An unbounded in-memory queue: turns a slow sender into unbounded memory use.
- A broker/outbox: provides stronger durability, but adds infrastructure beyond
  this single-process learning application.
