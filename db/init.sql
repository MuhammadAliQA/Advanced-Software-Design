-- P07: base hotel data. P09: PostgreSQL itself enforces the no-overlap invariant.
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE SEQUENCE IF NOT EXISTS reservation_ids START WITH 101;

CREATE TABLE rooms (
    number TEXT PRIMARY KEY,
    type TEXT NOT NULL,
    in_service BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE reservations (
    id TEXT PRIMARY KEY,
    guest_name TEXT NOT NULL,
    guest_email TEXT NOT NULL,
    room_number TEXT NOT NULL REFERENCES rooms(number),
    check_in DATE NOT NULL,
    check_out DATE NOT NULL,
    status TEXT NOT NULL DEFAULT 'Confirmed',
    special_request TEXT NOT NULL DEFAULT '',
    version_vector JSONB NOT NULL DEFAULT '{}'::jsonb,
    CONSTRAINT reservations_valid_stay CHECK (check_out > check_in),
    CONSTRAINT reservations_no_overlap EXCLUDE USING gist (
        room_number WITH =,
        daterange(check_in, check_out, '[)') WITH &&
    ) WHERE (status IN ('Pending', 'Confirmed'))
);

CREATE TABLE idempotency_keys (
    key TEXT PRIMARY KEY,
    request_hash TEXT NOT NULL,
    reservation_id TEXT REFERENCES reservations(id)
);

INSERT INTO rooms (number, type) VALUES
    ('R7', 'Standard'),
    ('R8', 'Deluxe');

-- P12: retain WAL until the asynchronous replica has replayed it.
SELECT pg_create_physical_replication_slot('replica');

-- P12b: one durable decision per booking coordinated with the payments database.
CREATE TABLE IF NOT EXISTS decisions (
    reservation_id TEXT PRIMARY KEY,
    decision       TEXT NOT NULL CHECK (decision IN ('commit', 'abort')),
    hotel_gid      TEXT NOT NULL,
    payments_gid   TEXT NOT NULL,
    decided_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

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
    handled_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ
);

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
