ALTER TABLE accounts
    ADD COLUMN IF NOT EXISTS closed BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS charges (
    request_id TEXT PRIMARY KEY,
    reservation_id TEXT NOT NULL,
    guest_email TEXT NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL CHECK (status IN ('Paid', 'Declined'))
);

CREATE TABLE IF NOT EXISTS refunds (
    request_id TEXT PRIMARY KEY,
    reservation_id TEXT NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL CHECK (status IN ('Refunded', 'Declined'))
);
