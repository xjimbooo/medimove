import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

DB_PATH = Path(os.getenv("MEDIMOVE_DB", Path(__file__).resolve().parent.parent / "medimove.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS locations (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('store', 'ward')),
    map_x REAL NOT NULL,
    map_y REAL NOT NULL,
    usage_per_hour REAL NOT NULL,
    safe_min REAL NOT NULL,
    next_delivery_at TEXT NOT NULL,
    counted_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batches (
    id TEXT PRIMARY KEY,
    location_id TEXT NOT NULL REFERENCES locations(id),
    item TEXT NOT NULL,
    qty REAL NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transfers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id TEXT NOT NULL REFERENCES locations(id),
    to_id TEXT NOT NULL REFERENCES locations(id),
    batch_id TEXT,
    qty INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('proposed', 'approved', 'rejected', 'in_transit', 'delivered')),
    explanation TEXT NOT NULL,
    reasons TEXT NOT NULL,
    donor_check TEXT NOT NULL,
    expiry_rescue INTEGER NOT NULL DEFAULT 0,
    expected_minutes REAL NOT NULL,
    created_at TEXT NOT NULL,
    approved_at TEXT,
    scanned_out_at TEXT,
    scanned_in_at TEXT,
    last_seen_zone TEXT,
    last_seen_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL
);
-- Demo clock ("now") and the before-transfer baseline used for the impact numbers.
CREATE TABLE IF NOT EXISTS kv (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def parse(s: str | None) -> datetime | None:
    return datetime.fromisoformat(s) if s else None


def get_kv(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_kv(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )


def now(conn: sqlite3.Connection) -> datetime:
    return datetime.fromisoformat(get_kv(conn, "now"))


def set_now(conn: sqlite3.Connection, t: datetime) -> None:
    set_kv(conn, "now", iso(t))


def audit(conn: sqlite3.Connection, actor: str, action: str, detail: str) -> None:
    conn.execute(
        "INSERT INTO audit_log (at, actor, action, detail) VALUES (?, ?, ?, ?)",
        (iso(now(conn)), actor, action, detail),
    )
