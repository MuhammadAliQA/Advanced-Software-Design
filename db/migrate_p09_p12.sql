-- Upgrade a P08 data volume without deleting bookings.

CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SEQUENCE IF NOT EXISTS reservation_ids START WITH 101;

SELECT setval(
    'reservation_ids',
    GREATEST(
        101,
        COALESCE(MAX(substring(id FROM 2)::bigint), 100) + 1
    ),
    false
)
FROM reservations;

DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'reservations_no_overlap'
          AND conrelid = 'reservations'::regclass
    ) THEN
        ALTER TABLE reservations
            ADD CONSTRAINT reservations_no_overlap EXCLUDE USING gist (
                room_number WITH =,
                daterange(check_in, check_out, '[)') WITH &&
            ) WHERE (status = 'Confirmed');
    END IF;
END
$migration$;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    request_hash TEXT NOT NULL,
    reservation_id TEXT REFERENCES reservations(id)
);

SELECT pg_create_physical_replication_slot('replica')
WHERE NOT EXISTS (
    SELECT 1 FROM pg_replication_slots WHERE slot_name = 'replica'
);
