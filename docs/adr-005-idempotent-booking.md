# ADR-005: idempotency keys for booking retries

## Status
Accepted (P11)

## Context
A booking may commit even if the client loses its reply. Repeating the request
without a key makes the same guest receive 409 for the room she already booked.

## Decision
When `Idempotency-Key` is present, hash the canonical request fields
(`guest_name|guest_email|room_number|check_in|check_out`) with MD5 and store the
key, hash, and resulting reservation ID in PostgreSQL. Claim the key and insert
the reservation in one transaction. A duplicate key with the same hash
replays the original 201 response; the same key with a different hash returns
422. Requests without the header retain the existing behavior.

## Consequences
Concurrent retries serialize on the key's primary key. A transaction failure
rolls back both the key and the reservation. Keys are retained indefinitely in
this learning implementation; a production retention policy is still needed.
The hash identifies request equality; it is not used for authentication.

## Rejected
- Keeping idempotency keys only in process memory: retries can reach another
  instance and a restart would forget completed requests.
- Committing the key separately from the reservation: can leave a key pointing
  to no booking.
- Treating every repeated key as success without comparing the request: could
  return a booking for different request data.
