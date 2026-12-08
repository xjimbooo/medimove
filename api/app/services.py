"""Reads and changes the demo state. Every change is written to the audit log."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from app import db, engine, seed

OPEN_STATUSES = ("proposed", "approved", "in_transit")


class ActionError(Exception):
    """A request that doesn't fit the current state (shown to the user as a 409)."""


def load_locations(conn: sqlite3.Connection) -> list[engine.Location]:
    locs: dict[str, engine.Location] = {}
    for r in conn.execute("SELECT * FROM locations ORDER BY rowid"):
        locs[r["id"]] = engine.Location(
            id=r["id"],
            name=r["name"],
            kind=r["kind"],
            usage_per_hour=r["usage_per_hour"],
            safe_min=r["safe_min"],
            next_delivery_at=db.parse(r["next_delivery_at"]),
            counted_at=db.parse(r["counted_at"]),
        )
    for r in conn.execute("SELECT * FROM batches WHERE qty > 0 ORDER BY expires_at"):
        locs[r["location_id"]].batches.append(engine.Batch(r["id"], r["qty"], db.parse(r["expires_at"])))
    return list(locs.values())


def refresh_recommendations(conn: sqlite3.Connection) -> None:
    """Propose a transfer for any ward that will run short and has nothing already on the way or rejected."""
    now = db.now(conn)
    locations = load_locations(conn)
    for loc in locations:
        if loc.kind != "ward":
            continue
        busy = conn.execute(
            f"SELECT 1 FROM transfers WHERE to_id = ? AND status IN ({','.join('?' * len(OPEN_STATUSES))}, 'rejected')",
            (loc.id, *OPEN_STATUSES),
        ).fetchone()
        if busy:
            continue
        rec = engine.recommend(loc, locations, now)
        if rec is None:
            continue
        conn.execute(
            "INSERT INTO transfers (from_id, to_id, batch_id, qty, status, explanation, reasons, donor_check,"
            " expiry_rescue, expected_minutes, created_at) VALUES (?, ?, ?, ?, 'proposed', ?, ?, ?, ?, ?, ?)",
            (
                rec.from_id,
                rec.to_id,
                rec.batch_id,
                rec.qty,
                rec.explanation,
                json.dumps(rec.reasons),
                rec.donor_check,
                rec.expiry_rescue,
                engine.EXPECTED_RUN_MINUTES,
                db.iso(now),
            ),
        )
        db.audit(conn, "MediMove", "Transfer proposed", rec.explanation)


def spike(conn: sqlite3.Connection) -> None:
    """Replay the 11 PM story: Ward B's shelf photo shows 40 sets and usage jumps to 8 an hour."""
    if conn.execute("SELECT 1 FROM transfers").fetchone():
        raise ActionError("The spike has already been replayed. Reset the demo first.")
    now = db.now(conn)
    conn.execute("UPDATE batches SET qty = ? WHERE location_id = 'ward-b'", (seed.SPIKE_STOCK,))
    conn.execute(
        "UPDATE locations SET usage_per_hour = ?, counted_at = ? WHERE id = 'ward-b'",
        (seed.SPIKE_USAGE, db.iso(now)),
    )
    db.audit(
        conn,
        "Nurse Aina",
        "Shelf counted",
        f"Ward B: {seed.SPIKE_STOCK} sets on the shelf. Usage now {seed.SPIKE_USAGE} an hour.",
    )
    save_baseline(conn)
    refresh_recommendations(conn)


def save_baseline(conn: sqlite3.Connection) -> None:
    """Record what the night looks like with no transfer, for the before/after table."""
    now = db.now(conn)
    locations = load_locations(conn)
    wards = [l for l in locations if l.kind == "ward"]
    short = {}
    runs_out = {}
    for w in wards:
        so = engine.stockout(w.stock, w.usage_per_hour, now, w.next_delivery_at)
        short[w.id] = so.shortfall
        runs_out[w.id] = db.iso(so.runs_out_at) if so.runs_out_at else None
    expiring = {w.id: sum(engine.expiry_spare(w.batches, w.usage_per_hour, now).values()) for w in wards}
    db.set_kv(conn, "baseline", {"at": db.iso(now), "shortfall": short, "runs_out_at": runs_out, "expiring": expiring})


def get_transfer(conn: sqlite3.Connection, transfer_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM transfers WHERE id = ?", (transfer_id,)).fetchone()
    if row is None:
        raise LookupError(f"Transfer {transfer_id} not found")
    return row


def location_name(conn: sqlite3.Connection, loc_id: str) -> str:
    return conn.execute("SELECT name FROM locations WHERE id = ?", (loc_id,)).fetchone()["name"]


def describe(conn: sqlite3.Connection, t: sqlite3.Row) -> str:
    return f"{t['qty']} sets, {location_name(conn, t['from_id'])} to {location_name(conn, t['to_id'])}"


def approve(conn: sqlite3.Connection, transfer_id: int, note: str | None) -> None:
    t = get_transfer(conn, transfer_id)
    if t["status"] != "proposed":
        raise ActionError(f"Transfer {transfer_id} is {t['status']}, not waiting for approval.")
    conn.execute(
        "UPDATE transfers SET status = 'approved', approved_at = ? WHERE id = ?", (db.iso(db.now(conn)), transfer_id)
    )
    db.audit(conn, "Supervisor", "Transfer approved", describe(conn, t) + (f". Note: {note}" if note else "."))


def reject(conn: sqlite3.Connection, transfer_id: int, note: str | None) -> None:
    t = get_transfer(conn, transfer_id)
    if t["status"] != "proposed":
        raise ActionError(f"Transfer {transfer_id} is {t['status']}, not waiting for approval.")
    conn.execute("UPDATE transfers SET status = 'rejected' WHERE id = ?", (transfer_id,))
    db.audit(conn, "Supervisor", "Transfer rejected", describe(conn, t) + (f". Note: {note}" if note else "."))


def scan(conn: sqlite3.Connection, transfer_id: int, kind: str, zone: str, scanned_at: datetime | None) -> None:
    """A runner's scan. scanned_at keeps the phone's original time when it syncs after being offline."""
    t = get_transfer(conn, transfer_id)
    # Times are naive "ward local" time throughout; drop any offset the phone sends.
    at = scanned_at.replace(tzinfo=None) if scanned_at else db.now(conn)
    if kind == "out":
        if t["status"] != "approved":
            raise ActionError(f"Transfer {transfer_id} is {t['status']}; it can only be scanned out once approved.")
        batch = conn.execute("SELECT * FROM batches WHERE id = ?", (t["batch_id"],)).fetchone()
        if batch is None or batch["qty"] < t["qty"]:
            raise ActionError("The donor batch no longer has enough sets.")
        conn.execute("UPDATE batches SET qty = qty - ? WHERE id = ?", (t["qty"], t["batch_id"]))
        conn.execute(
            "UPDATE transfers SET status = 'in_transit', scanned_out_at = ?, last_seen_zone = ?, last_seen_at = ?"
            " WHERE id = ?",
            (db.iso(at), zone, db.iso(at), transfer_id),
        )
        db.audit(conn, "Runner Ravi", "Scanned out", f"{describe(conn, t)}. At {zone}.")
    elif kind == "in":
        if t["status"] != "in_transit":
            raise ActionError(f"Transfer {transfer_id} is {t['status']}; it can only be scanned in while in transit.")
        batch = conn.execute("SELECT * FROM batches WHERE id = ?", (t["batch_id"],)).fetchone()
        new_id = f"{t['batch_id']}-T{transfer_id}"
        conn.execute(
            "INSERT INTO batches (id, location_id, item, qty, expires_at) VALUES (?, ?, ?, ?, ?)",
            (new_id, t["to_id"], batch["item"], t["qty"], batch["expires_at"]),
        )
        conn.execute(
            "UPDATE transfers SET status = 'delivered', scanned_in_at = ?, last_seen_zone = ?, last_seen_at = ?"
            " WHERE id = ?",
            (db.iso(at), zone, db.iso(at), transfer_id),
        )
        db.audit(conn, "Runner Ravi", "Scanned in", f"{describe(conn, t)}. At {zone}. Both forecasts updated.")
    else:
        raise ActionError("kind must be 'out' or 'in'")


def heartbeat(conn: sqlite3.Connection, transfer_id: int, zone: str) -> None:
    """The runner's phone reports where it is (the last signal before the lift)."""
    t = get_transfer(conn, transfer_id)
    if t["status"] != "in_transit":
        raise ActionError(f"Transfer {transfer_id} is not in transit.")
    at = db.now(conn)
    conn.execute("UPDATE transfers SET last_seen_zone = ?, last_seen_at = ? WHERE id = ?", (zone, db.iso(at), transfer_id))
    db.audit(conn, "Runner Ravi", "Location update", f"{zone}.")


def advance(conn: sqlite3.Connection, minutes: float) -> None:
    """Move the demo clock and use up stock at each ward's usage rate, earliest-expiring batch first."""
    if minutes <= 0:
        raise ActionError("minutes must be positive")
    start = db.now(conn)
    end = start + timedelta(minutes=minutes)
    for loc in conn.execute("SELECT id, usage_per_hour FROM locations WHERE kind = 'ward'").fetchall():
        to_use = loc["usage_per_hour"] * minutes / 60
        for b in conn.execute(
            "SELECT id, qty FROM batches WHERE location_id = ? AND qty > 0 ORDER BY expires_at", (loc["id"],)
        ).fetchall():
            if to_use <= 0:
                break
            take = min(b["qty"], to_use)
            conn.execute("UPDATE batches SET qty = qty - ? WHERE id = ?", (take, b["id"]))
            to_use -= take
    db.set_now(conn, end)
    db.audit(conn, "Demo", "Clock moved", f"+{round(minutes)} min.")
    refresh_recommendations(conn)
