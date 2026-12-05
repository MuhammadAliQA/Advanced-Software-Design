# P12c — Special-request clash report

Each device sends the version vector it last observed. The server compares vectors component-wise:

| Edit | Submitted vector | Stored before edit | Result |
|---|---|---|---|
| Device A changes “Quiet room” | `{}` | `{}` | Accepted; stored version becomes `{A: 1}` |
| A replays its old copy | `{}` | `{A: 1}` | `409 VersionStale`; no value is overwritten |
| Device B changes “Ground floor” offline | `{B: 1}` | `{A: 1}` | `409 EditClash`; both values/vectors are preserved in `clashes` |

Use `PUT /reservations/{id}/special-request` with `machine_id` (`A` or `B`), `special_request`, and `version`. The current value stays visible on the reservation; the rejected concurrent proposal remains in `clashes` for the front desk to reconcile. The API does not silently choose a winner.

```sql
SELECT reservation_id, machine_id, current_text, current_vector,
       proposed_text, proposed_vector, created_at
FROM clashes ORDER BY id;
```
