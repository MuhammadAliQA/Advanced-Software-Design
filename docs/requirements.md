# Requirements: hotel booking app, version 1

## R1 · Search
A guest or receptionist can list the rooms that are free for given dates.
Check: an empty hotel, 12–14 November → R7 and R8.

## R2 · Book
A guest or receptionist can book a free room. The app answers with a reservation id.
Check: Maya books R7 for 12–14 November → Accepted R101.

## R3 · No clash
A room never has two Confirmed bookings on the same night. Check-out must be after check-in.
Check: Omar asks for R7 on 13–15 November → Unavailable; 15–15 November → InvalidDates.

More examples:
- Omar R7 13–15 November → Unavailable (shares the night of the 13th).
- Guest R7 14–16 November after Maya checks out → Accepted.
- Guest R8 20–22 November → Accepted; another guest R8 21–23 November → Unavailable (shares the night of the 21st).

## R4 · Cancel
A booking can be cancelled. It remains as Cancelled and no longer blocks the room.
Check: Maya cancels R101 → R7 is free again for 12–14 November.

## R5 · View
A booking can be looked up by its id.
Check: R101 → Maya, R7, 12–14 November, Confirmed.

## R6 · Notification failure
A failed confirmation message never removes or changes an accepted reservation.
Check: the email sender fails → Accepted R101 remains saved and the result reports `notification_failed`.

## P09–P12 reliability requirements
- The PostgreSQL exclusion constraint refuses overlapping confirmed stays, even if the application pre-check is bypassed.
- A bounded notification queue does not delay a saved booking; full-queue rejections are counted.
- An `Idempotency-Key` retry with the same body returns the original reservation; a different body returns 422.
- A newly written reservation can be read from the same device for five seconds; other eligible reads may use the asynchronous replica.
