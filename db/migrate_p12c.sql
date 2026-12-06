CREATE EXTENSION IF NOT EXISTS btree_gist;

ALTER TABLE rooms
    ADD COLUMN IF NOT EXISTS in_service BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE reservations
    ADD COLUMN IF NOT EXISTS special_request TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS version_vector JSONB NOT NULL DEFAULT '{}'::jsonb;

CREATE TABLE IF NOT EXISTS idempotency_keys (
    key TEXT PRIMARY KEY,
    request_hash TEXT NOT NULL,
    reservation_id TEXT REFERENCES reservations(id)
);

CREATE SEQUENCE IF NOT EXISTS reservation_ids START WITH 101;
SELECT setval(
    'reservation_ids',
    GREATEST(
        COALESCE(
            (SELECT MAX(substring(id FROM 2)::BIGINT)
             FROM reservations WHERE id ~ '^R[0-9]+$'),
            100
        ),
        (SELECT CASE WHEN is_called THEN last_value ELSE last_value - 1 END
         FROM reservation_ids),
        100
    ),
    TRUE
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conrelid = 'reservations'::regclass
          AND conname = 'reservations_no_overlap'
          AND pg_get_constraintdef(oid) ILIKE '%Pending%'
    ) THEN
        ALTER TABLE reservations DROP CONSTRAINT IF EXISTS reservations_no_overlap;
        ALTER TABLE reservations
            ADD CONSTRAINT reservations_no_overlap EXCLUDE USING gist (
                room_number WITH =,
                daterange(check_in, check_out, '[)') WITH &&
            ) WHERE (status IN ('Pending', 'Confirmed'));
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS saga_runs (
    reservation_id TEXT PRIMARY KEY REFERENCES reservations(id),
    status TEXT NOT NULL CHECK (
        status IN ('Held', 'Charged', 'Compensating', 'Completed', 'Compensated', 'Stuck')
    ),
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    detail TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS outbox (
    id BIGINT GENERATED ALWAYS AS IDENTITY (START WITH 9001) PRIMARY KEY,
    event TEXT NOT NULL,
    reservation_id TEXT NOT NULL REFERENCES reservations(id),
    payload JSONB NOT NULL,
    sent BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (reservation_id, event)
);

CREATE TABLE IF NOT EXISTS emails (
    note_id BIGINT PRIMARY KEY REFERENCES outbox(id),
    handled_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE emails ADD COLUMN IF NOT EXISTS sent_at TIMESTAMPTZ;

CREATE TABLE IF NOT EXISTS clashes (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reservation_id TEXT NOT NULL REFERENCES reservations(id),
    machine_id TEXT NOT NULL,
    current_text TEXT NOT NULL,
    current_vector JSONB NOT NULL,
    proposed_text TEXT NOT NULL,
    proposed_vector JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS outbox_unsent_idx ON outbox (id) WHERE sent = FALSE;

SELECT setval(
    pg_get_serial_sequence('outbox', 'id'),
    GREATEST(COALESCE((SELECT MAX(id) FROM outbox), 9000), 9000),
    TRUE
);
