# Ticket-app project scope (P01)

## Idea

Concert customers need a clear way to see whether tickets are available, book one ticket, and check the result of their booking. The organiser needs the booking count to stay within the 20-ticket capacity and customers should not accidentally receive two bookings for the same concert.

## Version-one scope

- View how many of the 20 unnumbered tickets remain for a concert.
- Book one ticket for a concert and receive a clear result and booking reference.
- Check the status of an existing booking.
- Enforce at most one confirmed ticket per customer per concert.
- Do not take payment in version one.

No coding or installation is part of this planning task.

## People and needs

- **Customer:** see availability, book one ticket, and check their saved booking.
- **Concert organiser:** know that no concert has more than 20 confirmed bookings.

## Later decisions

Payment, cancellations, refunds, waiting lists, and numbered seats are outside version one. If cancellations are added later, the organiser must decide when the released ticket becomes available again.

## Open question

How should the app safely decide which customer gets the last ticket if two customers try to book it at the same time? This remains a question for the next practice; this plan does not claim that a system has been implemented or tested.
