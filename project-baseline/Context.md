# System context (P01)

```text
Customer -> Ticket app: ask for Friday availability
Ticket app -> Customer: tickets remaining

Customer -> Ticket app: request one ticket for Friday
Ticket app -> Customer: confirmed booking + reference, or "Sold out" / existing booking

Customer -> Ticket app: check booking using its reference
Ticket app -> Customer: saved booking status

Concert organiser -> Ticket app: ask for Friday's confirmed booking count
Ticket app -> Concert organiser: confirmed count out of 20
```

The arrows show who sends each request and who receives its result. They describe the proposed system boundary only; no application or access-control design has been built or tested.
