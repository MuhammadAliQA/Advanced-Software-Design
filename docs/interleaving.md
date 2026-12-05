# Concurrent booking interleaving (P09)

The booking pre-check is useful for a readable 409, but it is not the invariant: two
transactions can both observe no overlapping reservation before either commits.

| Time | Maya's request | Omar's request |
| --- | --- | --- |
| 1 | `SELECT` finds no overlapping R7 booking | |
| 2 | | `SELECT` finds no overlapping R7 booking |
| 3 | Takes the next `reservation_ids` value and inserts | |
| 4 | | Takes a different sequence value and inserts |
| 5 | Commits | |
| 6 | | Database exclusion constraint rejects the overlapping range |

The rule uses half-open date ranges `[check_in, check_out)`: a guest checking out on
the day another checks in does not overlap. The `reservations_no_overlap` GiST exclusion
constraint applies to every confirmed insert, including inserts that bypass `BookingService`.

Run the API with `HOTEL_SLOW_STEP=0.5` (PowerShell: `$env:HOTEL_SLOW_STEP="0.5"; python main.py`)
and run `python tools/race_http.py` against it with an empty R7 date range. The
expected result is one 201 and one 409; then verify the primary has one confirmed row:

```sql
SELECT count(*) FROM reservations
WHERE room_number = 'R7' AND status = 'Confirmed'
  AND check_in < DATE '2026-11-14' AND check_out > DATE '2026-11-12';
```

Verified on 2026-12-05 against the Docker PostgreSQL 18 primary: `tools/race_http.py`
returned one 201 and one 409, and a direct insert that bypassed the service was
rejected by `reservations_no_overlap`. The confirmed-row count was one; the race
winner was then cancelled. The store now locks the parent room row before
inserting, so simultaneous application writes to that room serialize before
the exclusion check.

The extended `python tools/race_load.py` check ran 100 independent same-room
pairs, in batches of 10. Every pair returned one 201 and one 409, PostgreSQL
had exactly one confirmed row per date range, and all 100 test bookings were
cancelled after verification.
