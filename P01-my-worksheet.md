# P01 · My project baseline worksheet

## Programming example

Explain one function you have used. If you have used an object or class, add an example; otherwise write not yet.

I have used Python functions such as `find_free_rooms(stay)`: it accepts the dates of a concert/ticket request, checks each room or ticket against existing bookings, and returns the available choices. A class groups related data and behaviour; for example, a `Booking` object could hold a customer, a concert, and a status.

## SQL starting point

How would you find Alex’s saved booking in a table?

Assuming a table named `bookings` with `booking_id`, `customer_name`, `concert_id`, and `status` columns:

```sql
SELECT booking_id, concert_id, status
FROM bookings
WHERE customer_name = 'Alex';
```

This is a conceptual example; the worksheet does not define a real ticket-app database schema.

## Computer starting point

What happens to unsaved working data when an app closes?

Unsaved working data is usually held in the app's memory. If the app closes before saving it, that data may be lost; a file or database write is what makes it persist.

## Personal learning goal

Write one question you want to be able to answer.

How can an app safely stop two customers from both booking the last ticket?

## People, needs and first-version scope

Name the customer, concert organiser and support needs: action and result. Include availability, book and check status now; exclude payment, cancellations and waitlist from version one.

**Customer:** wants to see availability, book one unnumbered ticket, and check the saved booking and its status.

**Concert organiser:** wants the confirmed booking count and list, with no more than 20 tickets assigned to one concert.

**Support:** needs to look up a reported booking and explain its status, subject to an access policy that the organiser must decide.

**First version includes:** availability, one-ticket booking, and checking a saved booking. **Excluded:** payment, cancellations, refunds, waiting lists, and numbered seats.

## Unresolved policies

Record a question about waiting lists, cancellation or tickets per customer. Say who could answer it.

If cancellations are added later, when does the cancelled ticket become available again, and can it be transferred or refunded? The concert organiser should decide this policy before it is implemented. For version one, payment and cancellation are excluded. The one-ticket-per-customer rule applies per concert.

## Three functional needs

Write availability, booking and checking saved status. For each: starting situation, action, visible result and saved-data change (or no change).

1. **Availability:** Start with 19 of 20 Friday tickets confirmed. Emma checks Friday. Show “1 ticket available”; do not change saved bookings (still 19).
2. **Book:** Start with 19 of 20 confirmed and Alex has no Friday booking. Alex clicks Book. Show “Confirmed, reference B20”; save one booking (total 20). B20 is an illustrative reference.
3. **Check status:** Start with Alex's confirmed Friday booking B20 already saved. Alex looks it up. Show “Confirmed, B20”; do not create or change a booking (total stays 20).

## Booking rules

For one concert: confirmed bookings must not exceed capacity; each customer has at most one booking. Include a sold-out example.

**Capacity:** A concert has 20 tickets; confirmed bookings must never exceed 20.

**One per customer per concert:** A customer can have at most one confirmed booking for the same concert. If they click Book again, return their existing booking instead of adding another.

**Sold-out example:** Start with 20 confirmed Friday bookings. Alex clicks Book. Show “Sold out”; do not save a booking; the count remains 20.

## Three quality concerns

For each, name conditions, required outcome and a proposed check. Example: keyboard-only customer can reach Book and read its result. Mark undecided numeric targets as to agree; do not claim measured results.

1. **Capacity/correctness:** At 20/20, a customer requests a ticket. Required outcome: “Sold out”, no new booking, count remains 20. Proposed check: inspect the message and saved count after the request.
2. **Accessibility:** A keyboard-only customer uses availability, Book, and check status. Required outcome: each action is reachable and the result can be read. Proposed check: complete the path using only a keyboard and note any inaccessible control.
3. **Reliability under overlap:** Start at 19/20 and have two customers request the last ticket at once. Required outcome: exactly one new booking, one “Sold out”, total 20. Proposed check: repeat simultaneous requests and inspect both messages and the final count. How to guarantee this remains a design question.

Numeric response-time targets and test load are to agree; nothing was measured for this planning worksheet.

## Context sketch

Show Customer, Ticket app, Organiser, Support and Email provider. Label the messages between them.

```text
Customer -> Ticket app: ask for concert availability
Ticket app -> Customer: remaining ticket count
Customer -> Ticket app: request one ticket / check booking reference
Ticket app -> Customer: confirmed reference / "Sold out" / saved status
Concert organiser -> Ticket app: request confirmed count or entry list
Ticket app -> Concert organiser: confirmed bookings for the concert
Support -> Ticket app: look up a reported booking
Ticket app -> Support: saved status (access policy to agree)
Ticket app -> Email provider: send booking confirmation
Email provider -> Ticket app: sent / failed
```

This is a proposed communication sketch, not an implemented or tested system.

## Five business terms

Define capacity, concert, confirmed booking, sold out and cancellation. Keep meanings consistent with your rules.

**Capacity:** the maximum confirmed tickets allowed for one concert; 20 in this classroom example.

**Concert:** one specific event; each concert has its own capacity and bookings.

**Confirmed booking:** a saved record giving one customer one ticket for one concert. The email may be pending or fail independently.

**Sold out:** all 20 tickets for the concert have confirmed bookings; another booking must not be added.

**Cancellation:** removing a customer's confirmed entitlement. It is not in version one; the organiser still needs to decide when the ticket is released and whether money is refunded if cancellation is introduced.

## Team responsibilities

Record who drafts and who checks each part. Each person writes their own reflection.

**Student name:** Otabek. **Partner:** add their name.

| Work | Drafter | Checker |
|---|---|---|
| Scope and people | Me | Partner |
| Booking examples and rules | Me | Partner |
| Context sketch and terms | Me | Partner |
| Final clarity review | Both | Both |

Each person must write their own reflection. Partner review and names have not been observed or supplied.

## Tool-access checklist

Editor, Git, Windows/Linux, database tools: available / not checked / help needed; owner and next action.

| Tool/environment | Status | What was checked | Owner / next action |
|---|---|---|---|
| Text editor (VS Code, Notepad) | Available | Windows commands found both editors | Otabek: use either to edit the worksheet |
| Git | Available | `git` command is installed; this folder is not a Git repository | Otabek: ask teacher whether Git is needed for this planning task |
| Windows | Available | Windows 11 Pro, 64-bit, build 26300 | Otabek: no setup needed for P01 |
| Python | Available | Python 3.12.10 is installed | Otabek: no coding required for P01 |
| Database client | Not available on PATH | `psql` command was not found; PostgreSQL service exists | Otabek: no database needed today; ask teacher if needed later |
| Docker | Installed; service not running during check | Docker command exists; no container work is required | Otabek: do not install/start anything for P01 |

P01 requires no coding or installation.

## Peer feedback and limits

Record one sentence before and after feedback, why it changed, an evidence label (proposed / simulated / observed) and a limitation.

**Before self-review:** “Booking should be fast.”

**After self-review:** “With 19 of 20 tickets taken, if two customers request the last ticket at the same time, exactly one booking should be saved, one customer should see ‘Sold out’, and the count should remain 20.”

**Why it changed:** the first sentence had no starting condition or testable outcome. The second makes the capacity rule and expected result checkable.

**Evidence label:** proposed requirement, not a measured result. **Limitation:** no real customer or partner supplied feedback yet; ask the partner to review it and record any change.

## Individual reflection

Explain one rule, your contribution, one uncertainty and your next learning goal.

**Contribution:** Otabek drafted the scope, examples, booking rules, and labelled context sketch, and checked that each example states both the customer message and saved-data result.

**Rule in my words:** a customer can hold at most one confirmed ticket for each concert; a repeat Book click returns the existing booking rather than creating another.

**Uncertainty:** how to safely choose one winner when two customers request the last ticket at the same time.

**Next learning goal:** understand how concurrent processes and database transactions can protect the last-ticket rule.

# My P01 activities and games

## Booking, saving and email have different jobs

- There is one ticket left. A customer clicks Book. Which part of the app should check if they can book it?
  My decision: Booking: checks and reserves tickets
  Consequence: The booking code checks whether a ticket is available. It must make sure that two customers cannot both book the last ticket.

## Design for capacity and correct overlapping work

- Every minute, 5 new orders arrive, but the kitchen can make only 2 meals. What happens to the number of orders still waiting?
  My decision: There are 3 more waiting orders each minute
  Consequence: Five orders arrive and two are finished. That leaves three more waiting each minute. After four minutes, twelve are waiting.

## Govern change and defend the design

- A team wants to run booking and email as separate programs. Which reason is worth looking into?
  My decision: “We need to update email without updating booking. Let’s check how much extra work that creates.”
  Consequence: The team has named a real need and something that could make the change harder. Now it can compare the options.

- A team says, “Our new version is faster.” How could they show that?
  My decision: Time both versions doing the same work
  Consequence: Testing both versions with the same kind and number of requests makes the comparison fairer. Record the times and the test conditions.

## Two customers want the last ticket

My choice: One
Consequence: Exactly one customer gets the last ticket; the other sees “Sold out”. The confirmed count remains 20. The app needs a safe way to make that decision, which is an open question for later work.


## Two clicks should still mean one booking

My choice: One booking
Consequence: Return the customer's existing booking reference and do not add another booking or increase the count.


## No reply does not mean no booking

My choice: Check My bookings
Consequence: Look up the customer's saved booking before trying again. A missing reply alone does not prove that the booking failed, so this avoids accidentally creating a duplicate.
