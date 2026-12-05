# Replica lag measurements (P12)

The measurements below were run locally on 2026-12-05 with Docker Desktop,
PostgreSQL 18, and an asynchronous physical replica. They are environment-specific,
not production capacity guarantees.

For an existing P08 data volume, first apply the schema/slot migration and restart
the primary so it reads the updated `db/pg_hba.conf`:

```powershell
Get-Content db/migrate_p09_p12.sql | docker compose exec -T db psql -U hotel -d hotel
docker compose restart db
docker compose up -d replica
```

The migration preserves existing reservations. It will stop if existing confirmed
reservations already overlap; resolve those rows before applying the constraint.
The migration was also applied to an isolated P08-shaped database containing an
existing R101 row: the row remained, the idempotency table and exclusion
constraint were added, and the next generated id was R102.

Run these commands after `docker compose up -d` and the replica becomes healthy:

```sql
SELECT replay_lag,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS bytes_behind
FROM pg_stat_replication;

CREATE TABLE lag_test (id int, note text);
INSERT INTO lag_test SELECT g, repeat('x', 100) FROM generate_series(1, 200000) g;
SELECT replay_lag,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS bytes_behind
FROM pg_stat_replication;
SELECT pg_sleep(1);
SELECT replay_lag,
       pg_wal_lsn_diff(pg_current_wal_lsn(), replay_lsn) AS bytes_behind
FROM pg_stat_replication;
DROP TABLE lag_test;
```

Record quiet, immediate-after-burst, and one-second-after-burst values here,
then repeat the burst three times and record catch-up duration. `bytes_behind`
is the useful immediate measure; `replay_lag` describes the last change
confirmed by the replica and can remain deceptively small during replay.

## Replica stop experiments

- Asynchronous mode: a stopped replica falls back for reads and does not block
  primary writes.
- Synchronous mode: set `synchronous_standby_names = '*'` and
  `synchronous_commit = 'remote_apply'` only for the experiment, then restore
  both settings. A stopped replica blocks commits; do not leave this enabled.

## Local results (2026-12-05)

Measured with PostgreSQL 18 primary/replica on Docker Desktop. At quiet baseline,
the replica was `streaming`/`async` with 0 bytes behind. For one 200,000-row,
100-byte payload burst, the immediate backlog was 11,985,416 bytes
(`replay_lag` 115 ms); it was 0 bytes one second later.

Three repeat bursts started with 23,167,088, 18,956,416, and 20,144,152 bytes
behind. Each caught up; measured from insert completion, catch-up took 20.9,
21.0, and 21.0 seconds. These timings are local-container measurements, not
production capacity guarantees.

For the synchronous-stop check, `pg_stat_replication` changed to `sync` after
setting `synchronous_standby_names='*'` and `synchronous_commit='remote_apply'`.
With the replica stopped, a write session was observed waiting on `SyncRep`;
restarting the replica let it commit after 4.1 seconds. Both settings were reset
afterward, and the replica returned to `async`.
