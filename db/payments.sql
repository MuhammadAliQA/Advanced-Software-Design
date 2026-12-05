-- P12b: the separate database that owns guest balances and deposits.

CREATE TABLE accounts (
    guest_email TEXT PRIMARY KEY,
    balance     NUMERIC(10, 2) NOT NULL CHECK (balance >= 0),
    closed      BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE payments (
    reservation_id TEXT PRIMARY KEY,
    guest_email    TEXT NOT NULL REFERENCES accounts(guest_email),
    amount         NUMERIC(10, 2) NOT NULL CHECK (amount > 0)
);

CREATE TABLE charges (
    request_id TEXT PRIMARY KEY,
    reservation_id TEXT NOT NULL,
    guest_email TEXT NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL CHECK (status IN ('Paid', 'Declined'))
);

CREATE TABLE refunds (
    request_id TEXT PRIMARY KEY,
    reservation_id TEXT NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL CHECK (status IN ('Refunded', 'Declined'))
);

INSERT INTO accounts (guest_email, balance) VALUES
    ('maya@example.com', 500),
    ('omar@example.com', 500),
    ('nora@example.com', 500),
    ('ali@example.com', 100);

-- Accounts used by tools/burst.py.
INSERT INTO accounts (guest_email, balance)
SELECT format('guest%s%s@example.com', night, room), 500
FROM generate_series(1, 15) AS night,
     unnest(ARRAY['R7', 'R8']) AS room;
