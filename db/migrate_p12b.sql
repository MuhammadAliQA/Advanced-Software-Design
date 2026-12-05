-- Apply to an existing P12 hotel database before starting the P12b app.
CREATE TABLE IF NOT EXISTS decisions (
    reservation_id TEXT PRIMARY KEY,
    decision       TEXT NOT NULL CHECK (decision IN ('commit', 'abort')),
    hotel_gid      TEXT NOT NULL,
    payments_gid   TEXT NOT NULL,
    decided_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
