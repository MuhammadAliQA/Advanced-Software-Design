from __future__ import annotations

from contextlib import closing
from pathlib import Path

import psycopg2

ROOT = Path(__file__).parent.parent


def apply_p12c_migrations(hotel_dsn: str, payments_dsn: str) -> None:
    """Apply idempotent P12c schema migrations to existing or fresh volumes."""
    for dsn, migration in (
        (hotel_dsn, "db/migrate_p12c.sql"),
        (payments_dsn, "db/migrate_payments_p12c.sql"),
    ):
        sql = (ROOT / migration).read_text(encoding="utf-8")
        with closing(psycopg2.connect(dsn)) as conn, conn:
            with conn.cursor() as cur:
                cur.execute(sql)
