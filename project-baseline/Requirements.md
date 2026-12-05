# Ticket requirements and rules (P01)

## Booking examples

### 1. An available ticket

- **Starting situation:** Friday's concert has 19 confirmed bookings out of 20. Alex has no booking for Friday.
- **Customer action:** Alex selects Friday and clicks **Book** once.
- **Message:** “Booking confirmed. Reference: B42.”
- **Saved-data result:** Save one confirmed booking for Alex. The total becomes 20.

### 2. The concert is sold out

- **Starting situation:** Friday's concert has 20 confirmed bookings out of 20. Alex has no booking for Friday.
- **Customer action:** Alex clicks **Book** for Friday.
- **Message:** “Sold out.”
- **Saved-data result:** Do not save another booking. The total stays at 20.

### 3. The same customer clicks Book twice

- **Starting situation:** Alex already has confirmed booking B42 for Friday. There are 20 confirmed bookings, including B42.
- **Customer action:** Alex clicks **Book** for Friday again (for example, because the first confirmation was not obvious).
- **Message:** “You already have a booking. Reference: B42.”
- **Saved-data result:** Return the existing B42 booking; do not create another record. The total stays at 20.

## Rules

1. A concert has a capacity of 20 tickets; confirmed bookings must never exceed 20.
2. Tickets are unnumbered; the customer books one ticket, not a particular seat.
3. A customer can have at most one confirmed booking per concert. A repeat request returns the existing booking.
4. Version one does not take payment.
5. A rejected request (sold out or duplicate) must not add another booking.

## Question to carry forward

If two customers try to book the last ticket at nearly the same time, how will the app ensure that only one booking is saved and the other customer sees “Sold out”? This plan states the expected rule, not an implemented or tested solution.

## Quality concerns and proposed checks

- **Capacity:** start at 20/20 and try to book; check that the result says “Sold out” and the count remains 20.
- **Duplicate booking:** start with Alex's B42 and click Book again; check that B42 is returned and no second record is added.
- **Simultaneous requests:** start at 19/20 and have two customers try to book; the expected final count is 20 with exactly one new booking. The protection mechanism remains an open design question.

Numeric response-time targets have not been agreed or measured.
