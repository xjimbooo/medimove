"""Demo data: one night shift, IV drip sets, a central store, four wards and the operating theatre.

All people and figures are made up for the demo.
"""

import sqlite3
from datetime import datetime, timedelta

from app import db

ITEM = "IV drip set"
SHIFT_START = datetime(2026, 12, 8, 23, 0)
DELIVERY = datetime(2026, 12, 9, 7, 0)

# (id, name, kind, map_x, map_y, usage_per_hour, safe_min). Each starts at its typical rate.
LOCATIONS = [
    ("store", "Central store", "store", 80, 200, 0, 0),
    ("ward-a", "Ward A", "ward", 300, 80, 3, 10),
    ("ward-b", "Ward B", "ward", 540, 80, 4, 10),
    ("ward-c", "Ward C", "ward", 540, 320, 2 / 24, 10),  # 2 a day
    ("ward-d", "Ward D", "ward", 300, 320, 4, 10),
    ("theatre", "Theatre", "theatre", 80, 320, 0, 0),  # receives planned bulk transfers only
]

# (id, location_id, qty, days_to_expiry)
BATCHES = [
    ("S-001", "store", 500, 365),
    ("A-101", "ward-a", 60, 60),
    ("B-201", "ward-b", 64, 90),
    ("C-301", "ward-c", 60, 14),  # will mostly expire unused
    ("C-302", "ward-c", 60, 90),
    ("D-401", "ward-d", 70, 45),
]

# Ward B's demand spike: the shelf photo shows 40 left, and usage jumps to 8 an hour (twice its usual 4).
SPIKE_STOCK = 40
SPIKE_USAGE = 8

# Demo controls.
BUSY = {
    # Ward C admits a run of patients: its normal rate changes, so it needs its stock itself.
    "ward-c": {"usage": 14, "lasting": True, "why": "admitted 6 patients on IV therapy"},
    # Ward A has a surge: usage jumps now, but its normal rate is unchanged.
    "ward-a": {"usage": 14, "lasting": False, "why": "has a surge of emergency admissions"},
}
BULK_FROM, BULK_TO, BULK_QTY = "ward-a", "theatre", 20

# Simulated contacts (not real numbers).
CONTACTS = {
    "supervisor": ("Night supervisor", "+60 12-000 0001"),
    "runner": ("Runner Ravi", "+60 12-000 0002"),
}


def reset(conn: sqlite3.Connection) -> None:
    mode = db.get_kv(conn, "forecast_mode", "ai")  # keep the chosen forecast across restarts
    for table in db.TABLES:
        conn.execute(f"DELETE FROM {table}")
    conn.execute("DELETE FROM sqlite_sequence")
    db.set_now(conn, SHIFT_START)
    db.set_kv(conn, "forecast_mode", mode)
    for loc_id, name, kind, x, y, usage, safe_min in LOCATIONS:
        conn.execute(
            "INSERT INTO locations (id, name, kind, map_x, map_y, usage_per_hour, typical_per_hour, safe_min,"
            " next_delivery_at, counted_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (loc_id, name, kind, x, y, usage, usage, safe_min, db.iso(DELIVERY), db.iso(SHIFT_START)),
        )
    for bid, loc_id, qty, days in BATCHES:
        conn.execute(
            "INSERT INTO batches (id, location_id, item, qty, expires_at) VALUES (?, ?, ?, ?, ?)",
            (bid, loc_id, ITEM, qty, db.iso(SHIFT_START + timedelta(days=days))),
        )
    db.audit(conn, "System", "Demo reset", "Night shift starts at 11:00 PM. All wards stocked.")


def seed_if_empty() -> None:
    db.init()
    with db.connect() as conn:
        if conn.execute("SELECT COUNT(*) FROM locations").fetchone()[0] == 0:
            reset(conn)
