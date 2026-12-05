# Hotel contexts

## Words

| Word | Meaning here | Name in our code |
| --- | --- | --- |
| Room | A sellable room with a number and type | `Room` |
| Room number | Stable identifier such as R7 | `Room.number` |
| Room type | Standard or Deluxe | `Room.type` |
| Room catalogue | All rooms the hotel sells | `RoomCatalog` |
| Nightly price | Price for one night, based on room type | Not in code yet |
| Stay | Check-in to check-out; check-out is excluded | `DateRange` |
| Reservation | Guest, room, stay, status and id | `Reservation` |
| Reservation id | Identifier such as R101 | `Reservation.id` |
| Guest | Name and email address | `Guest` |
| Confirmed | Reservation blocks its nights | `ReservationStatus.CONFIRMED` |
| Cancelled | Reservation remains in history but frees its nights | `ReservationStatus.CANCELLED` |
| Deposit | 30% of the stay price | Not in code yet |
| Payment | Attempt to take or refund money | `PaymentStatus` |
| Paid | Deposit was taken successfully | `PaymentStatus.PAID` |
| Declined | Deposit was refused | `PaymentStatus.DECLINED` |
| Confirmation | Message carrying reservation details | `Confirmation` |
| Sent | Notification delivery state | Not in code yet |
| Failed | Notification delivery failed | Not in code yet |

## Rooms
- **Job:** Own inventory, room type, availability-for-sale, and future nightly price.
- **Words:** Room, room number, room type, nightly price.
- **Rules this context owns:** A room out of service is not offered; nightly price depends on room type.
- **Needs from other contexts:** Nothing.
- **Tells other contexts:** The room catalogue and room details.

## Reservations
- **Job:** Own guest stays, reservation status, booking, cancellation, and availability rules.
- **Words:** Stay, check-in, check-out, reservation, reservation id, guest, Confirmed, Cancelled.
- **Rules this context owns:** No overlapping confirmed stays; checkout is after check-in; cancelling frees the nights.
- **Needs from other contexts:** Rooms supplies the catalogue; Payments may answer a deposit request.
- **Tells other contexts:** A reservation was confirmed or cancelled.

## Payments
- **Job:** Own deposits, refunds, and payment status.
- **Words:** Deposit, payment, Paid, Declined.
- **Rules this context owns:** Deposit is 30% of the stay price; only a Paid deposit can be refunded.
- **Needs from other contexts:** Rooms supplies room prices; Reservations supplies stay duration and reservation identity.
- **Tells other contexts:** Payment result and payment status. Payment processing is not implemented yet.

## Notifications
- **Job:** Deliver email or SMS confirmations and track delivery independently of reservation status.
- **Words:** Confirmation, Sent, Failed.
- **Rules this context owns:** A failed message is recorded as Failed and never changes the reservation.
- **Needs from other contexts:** Reservations supplies the confirmation details.
- **Tells other contexts:** Delivery result. The current bounded queue reports aggregate counters.

## Same word, different meaning

| Word | Rooms | Reservations | Payments | Notifications |
| --- | --- | --- | --- | --- |
| Room | R8, Deluxe, price, possibly out of service | Room number on a reservation | Not used | Room number in the message |
| Status | Inventory state | Confirmed or Cancelled | Paid or Declined | Sent or Failed |
| Cancel | Remove a room from sale | Cancel a reservation and free nights | Cancel/refund a payment | Not a reservation cancellation |

If all four statuses were one field, a failed SMS could overwrite Confirmed and make the hotel lose the room reservation because a message failed.

## Rule owners

| Card | Rule | Owner | Why |
| --- | --- | --- | --- |
| 1 | No two Confirmed reservations share a room-night. | Reservations | It owns the reservation set; PostgreSQL enforces this invariant. |
| 2 | Check-out is after check-in. | Reservations | It owns the stay dates. |
| 3 | Cancelling frees the nights. | Reservations | It owns reservation status and overlap decisions. |
| 4 | An out-of-service room is not offered. | Rooms | It owns room inventory state. |
| 5 | Nightly price depends on room type. | Rooms | It owns room type and future price data. |
| 6 | Deposit is 30% of stay price. | Payments | It owns money rules and asks Rooms for price. |
| 7 | Only a Paid deposit can be refunded. | Payments | It owns payment status. |
| 8 | Failed message never changes reservation status. | Notifications | It owns message delivery status. |

## Between contexts

| Border | Kind | Message or question | Fields |
| --- | --- | --- | --- |
| Reservations → Rooms | Query | Which rooms exist? | Room number, type; future price and service state |
| Reservations → Payments | Request | Take the deposit | Reservation id, amount; future payment result |
| Reservations → Notifications | Event | `ReservationConfirmed` | Reservation id, guest email, room number, check-in, check-out |

The notification event is handed off without waiting for delivery. Failure affects notification reporting, not the confirmed reservation.
