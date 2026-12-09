"""Reads and changes the demo state. Every change is written to the audit log.

After any change, refresh() re-checks every open proposal against the new situation (a donor that
got busy is refused and replaced), proposes transfers for wards that will now run short, and sends
the simulated SMS that the new state calls for.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta

from app import db, engine, forecast, seed

OPEN_STATUSES = ("proposed", "approved", "in_transit")
MODES = ("ai", "simple")


class ActionError(Exception):
    """A request that doesn't fit the current state (shown to the user as a 409)."""


# ---------------------------------------------------------------- reading


def mode(conn: sqlite3.Connection) -> str:
    return db.get_kv(conn, "forecast_mode", "ai")


def load_locations(conn: sqlite3.Connection, ignore_transfer: int | None = None) -> list[engine.Location]:
    """All locations with their batches, the forecast (in AI mode), and stock already promised away.

    ignore_transfer leaves one proposal out of the promised stock, so it can be re-checked on its own.
    """
    now = db.now(conn)
    use_model = mode(conn) == "ai"
    locs: dict[str, engine.Location] = {}
    for r in conn.execute("SELECT * FROM locations ORDER BY rowid"):
        loc = engine.Location(
            id=r["id"],
            name=r["name"],
            kind=r["kind"],
            usage_per_hour=r["usage_per_hour"],
            typical_per_hour=r["typical_per_hour"],
            safe_min=r["safe_min"],
            next_delivery_at=db.parse(r["next_delivery_at"]),
            counted_at=db.parse(r["counted_at"]),
        )
        if use_model and loc.kind == "ward":
            loc.forecast = forecast.get().curve(now.hour + now.minute / 60, loc.usage_per_hour, loc.typical_per_hour)
        locs[loc.id] = loc
    for r in conn.execute("SELECT * FROM batches WHERE qty > 0 ORDER BY expires_at"):
        locs[r["location_id"]].batches.append(engine.Batch(r["id"], r["qty"], db.parse(r["expires_at"])))
    for r in conn.execute(
        "SELECT from_id, SUM(qty) AS q FROM transfers WHERE status IN ('proposed', 'approved') AND id != ?"
        " GROUP BY from_id",
        (ignore_transfer or -1,),
    ):
        locs[r["from_id"]].committed_out = r["q"]
    return list(locs.values())


def get_transfer(conn: sqlite3.Connection, transfer_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM transfers WHERE id = ?", (transfer_id,)).fetchone()
    if row is None:
        raise LookupError(f"Transfer {transfer_id} not found")
    return row


def location_name(conn: sqlite3.Connection, loc_id: str) -> str:
    return conn.execute("SELECT name FROM locations WHERE id = ?", (loc_id,)).fetchone()["name"]


def describe(conn: sqlite3.Connection, t: sqlite3.Row) -> str:
    return f"{t['qty']} sets, {location_name(conn, t['from_id'])} to {location_name(conn, t['to_id'])}"


# ---------------------------------------------------------------- proposals


def _insert_proposal(conn: sqlite3.Connection, rec: engine.Recommendation) -> int:
    cur = conn.execute(
        "INSERT INTO transfers (from_id, to_id, batch_id, qty, kind, status, explanation, reasons, donor_check,"
        " ruled_out, expiry_rescue, expected_minutes, created_at)"
        " VALUES (?, ?, ?, ?, 'rescue', 'proposed', ?, ?, ?, ?, ?, ?, ?)",
        (
            rec.from_id,
            rec.to_id,
            rec.batch_id,
            rec.qty,
            rec.explanation,
            json.dumps(rec.reasons),
            rec.donor_check,
            json.dumps(rec.ruled_out),
            rec.expiry_rescue,
            engine.EXPECTED_RUN_MINUTES,
            db.iso(db.now(conn)),
        ),
    )
    db.audit(conn, "MediMove", "Transfer proposed", rec.explanation)
    send_sms(
        conn,
        f"shortage:{cur.lastrowid}",
        "supervisor",
        f"MediMove: {rec.explanation} Approve or reject on the dashboard.",
    )
    return cur.lastrowid


def _revalidate(conn: sqlite3.Connection) -> None:
    """Re-check proposals nobody has approved yet; replace any that no longer hold."""
    now = db.now(conn)
    for t in conn.execute("SELECT * FROM transfers WHERE status = 'proposed' AND kind = 'rescue'").fetchall():
        locations = load_locations(conn, ignore_transfer=t["id"])
        receiver = next(l for l in locations if l.id == t["to_id"])
        rec = engine.recommend(receiver, locations, now)
        if rec and (rec.from_id, rec.batch_id, rec.qty) == (t["from_id"], t["batch_id"], t["qty"]):
            # Same move; refresh the wording, since the numbers behind it may have changed.
            conn.execute(
                "UPDATE transfers SET explanation = ?, reasons = ?, donor_check = ?, ruled_out = ?, expiry_rescue = ?"
                " WHERE id = ?",
                (rec.explanation, json.dumps(rec.reasons), rec.donor_check, json.dumps(rec.ruled_out), rec.expiry_rescue, t["id"]),
            )
            continue
        if rec is None:
            reason = f"{receiver.name} no longer runs short before its delivery."
        elif rec.from_id != t["from_id"] and t["from_id"] in rec.ruled_out:
            reason = rec.ruled_out[t["from_id"]]
        else:
            reason = f"A better move is available: {rec.qty} sets from {location_name(conn, rec.from_id)}."
        conn.execute(
            "UPDATE transfers SET status = 'withdrawn', withdrawn_reason = ? WHERE id = ?", (reason, t["id"])
        )
        db.audit(conn, "MediMove", "Proposal withdrawn", f"{describe(conn, t)}. {reason}")
        if rec is not None:
            _insert_proposal(conn, rec)


def _propose_new(conn: sqlite3.Connection) -> None:
    """Propose a transfer for any ward that will run short and has nothing on the way or rejected."""
    now = db.now(conn)
    for loc in load_locations(conn):
        if loc.kind != "ward":
            continue
        busy = conn.execute(
            "SELECT 1 FROM transfers WHERE to_id = ? AND kind = 'rescue'"
            " AND status IN ('proposed', 'approved', 'in_transit', 'rejected')",
            (loc.id,),
        ).fetchone()
        if busy:
            continue
        # Load again so this ward sees stock promised by proposals made earlier in this loop.
        locations = load_locations(conn)
        receiver = next(l for l in locations if l.id == loc.id)
        rec = engine.recommend(receiver, locations, now)
        if rec is not None:
            _insert_proposal(conn, rec)


def _notify_delays(conn: sqlite3.Connection) -> None:
    """SMS the runner and supervisor once when a run is late while the phone is still reporting.
    A phone that has gone quiet (lift, dead spot) shows "last seen" and sends nothing: no false alarm."""
    now = db.now(conn)
    for t in conn.execute("SELECT * FROM transfers WHERE status = 'in_transit'").fetchall():
        st = engine.transfer_state(
            t["status"], now, db.parse(t["scanned_out_at"]), None, db.parse(t["last_seen_at"]), t["last_seen_zone"],
            t["expected_minutes"],
        )
        if st.state != "delayed":
            continue
        late = round((now - db.parse(t["scanned_out_at"])).total_seconds() / 60)
        what = describe(conn, t)
        send_sms(
            conn, f"delay:{t['id']}:runner", "runner",
            f"MediMove: your run ({what}) is {late} min in, expected {round(t['expected_minutes'])}. Please update or ask for help.",
        )
        send_sms(
            conn, f"delay:{t['id']}:supervisor", "supervisor",
            f"MediMove: transfer of {what} is delayed ({late} min, expected {round(t['expected_minutes'])}). "
            f"Last at {t['last_seen_zone']}. Runner prompted.",
        )
        db.audit(conn, "MediMove", "Delay alert", f"{what}: {late} min, expected {round(t['expected_minutes'])}. SMS sent.")


def refresh(conn: sqlite3.Connection) -> None:
    _revalidate(conn)
    _propose_new(conn)
    _notify_delays(conn)


def send_sms(conn: sqlite3.Connection, key: str, to: str, body: str) -> None:
    """Simulated SMS: stored and shown on the dashboard, never actually sent. Same key = sent once."""
    name, number = seed.CONTACTS[to]
    conn.execute(
        "INSERT OR IGNORE INTO sms (at, to_name, to_number, body, key) VALUES (?, ?, ?, ?, ?)",
        (db.iso(db.now(conn)), name, number, body, key),
    )


# ---------------------------------------------------------------- story actions


def spike(conn: sqlite3.Connection) -> None:
    """Replay the 11 PM story: Ward B's shelf photo shows 40 sets and usage jumps to 8 an hour."""
    if conn.execute("SELECT 1 FROM transfers WHERE kind = 'rescue'").fetchone():
        raise ActionError("The spike has already been replayed. Restart the story first.")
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
    refresh(conn)


def save_baseline(conn: sqlite3.Connection) -> None:
    """Record what the night looks like with no transfer, for the before/after table."""
    now = db.now(conn)
    wards = [l for l in load_locations(conn) if l.kind == "ward"]
    short, runs_out = {}, {}
    for w in wards:
        so = engine.stockout_for(w, now)
        short[w.id] = so.shortfall
        runs_out[w.id] = db.iso(so.runs_out_at) if so.runs_out_at else None
    expiring = {w.id: sum(engine.expiry_spare(w.batches, w.long_rate, now).values()) for w in wards}
    db.set_kv(conn, "baseline", {"at": db.iso(now), "shortfall": short, "runs_out_at": runs_out, "expiring": expiring})


def approve(conn: sqlite3.Connection, transfer_id: int, note: str | None) -> None:
    t = get_transfer(conn, transfer_id)
    if t["status"] != "proposed":
        raise ActionError(f"Transfer {transfer_id} is {t['status']}, not waiting for approval.")
    conn.execute(
        "UPDATE transfers SET status = 'approved', approved_at = ? WHERE id = ?", (db.iso(db.now(conn)), transfer_id)
    )
    db.audit(conn, "Supervisor", "Transfer approved", describe(conn, t) + (f". Note: {note}" if note else "."))
    send_sms(
        conn,
        f"task:{transfer_id}",
        "runner",
        f"MediMove task: collect {t['qty']} {seed.ITEM}s (batch {t['batch_id']}) at {location_name(conn, t['from_id'])} "
        f"and take them to {location_name(conn, t['to_id'])}. Scan out and in.",
    )
    refresh(conn)


def reject(conn: sqlite3.Connection, transfer_id: int, note: str | None) -> None:
    t = get_transfer(conn, transfer_id)
    if t["status"] != "proposed":
        raise ActionError(f"Transfer {transfer_id} is {t['status']}, not waiting for approval.")
    conn.execute("UPDATE transfers SET status = 'rejected' WHERE id = ?", (transfer_id,))
    db.audit(conn, "Supervisor", "Transfer rejected", describe(conn, t) + (f". Note: {note}" if note else "."))
    refresh(conn)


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
        _add_batch(conn, t["to_id"], f"{t['batch_id']}-T{transfer_id}", batch["item"], t["qty"], batch["expires_at"])
        conn.execute(
            "UPDATE transfers SET status = 'delivered', scanned_in_at = ?, last_seen_zone = ?, last_seen_at = ?"
            " WHERE id = ?",
            (db.iso(at), zone, db.iso(at), transfer_id),
        )
        db.audit(conn, "Runner Ravi", "Scanned in", f"{describe(conn, t)}. At {zone}. Both forecasts updated.")
    else:
        raise ActionError("kind must be 'out' or 'in'")
    refresh(conn)


def _add_batch(conn: sqlite3.Connection, loc_id: str, batch_id: str, item: str, qty: float, expires_at: str) -> None:
    conn.execute(
        "INSERT INTO batches (id, location_id, item, qty, expires_at) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT(id) DO UPDATE SET qty = qty + excluded.qty",
        (batch_id, loc_id, item, qty, expires_at),
    )


def heartbeat(conn: sqlite3.Connection, transfer_id: int, zone: str) -> None:
    """The runner's phone reports where it is."""
    t = get_transfer(conn, transfer_id)
    if t["status"] != "in_transit":
        raise ActionError(f"Transfer {transfer_id} is not in transit.")
    at = db.now(conn)
    conn.execute("UPDATE transfers SET last_seen_zone = ?, last_seen_at = ? WHERE id = ?", (zone, db.iso(at), transfer_id))
    db.audit(conn, "Runner Ravi", "Location update", f"{zone}.")
    refresh(conn)


def advance(conn: sqlite3.Connection, minutes: float) -> None:
    """Move the demo clock and use up stock at each ward's current rate, earliest-expiring batch first."""
    if minutes <= 0:
        raise ActionError("minutes must be positive")
    _consume(conn, minutes)
    db.set_now(conn, db.now(conn) + timedelta(minutes=minutes))
    db.audit(conn, "Demo", "Clock moved", f"+{round(minutes)} min.")
    refresh(conn)


def _consume(conn: sqlite3.Connection, minutes: float) -> None:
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


# ---------------------------------------------------------------- demo controls


def delay(conn: sqlite3.Connection) -> None:
    """The run takes more than 15 minutes while the phone keeps reporting: a real delay, so alert."""
    t = conn.execute(
        "SELECT * FROM transfers WHERE status = 'in_transit' AND kind = 'rescue' ORDER BY id DESC"
    ).fetchone()
    if t is None:
        raise ActionError("Nothing is on the way. Scan a transfer out first.")
    elapsed = (db.now(conn) - db.parse(t["scanned_out_at"])).total_seconds() / 60
    _consume(conn, max(0.0, 16 - elapsed))
    db.set_now(conn, db.parse(t["scanned_out_at"]) + timedelta(minutes=max(16, elapsed)))
    db.audit(conn, "Demo", "Clock moved", "Run now more than 15 min.")
    heartbeat(conn, t["id"], "Corridor, Level 2")  # still reporting, so this is a delay, not a signal gap


def make_busy(conn: sqlite3.Connection, loc_id: str) -> None:
    cfg = seed.BUSY.get(loc_id)
    if cfg is None:
        raise ActionError(f"No busy scenario for {loc_id}.")
    busy = db.get_kv(conn, "busy", [])
    if loc_id in busy:
        raise ActionError(f"{location_name(conn, loc_id)} is already busy. Restart the story to undo.")
    typical_sql = ", typical_per_hour = ?" if cfg["lasting"] else ""
    params = [cfg["usage"], db.iso(db.now(conn))] + ([cfg["usage"]] if cfg["lasting"] else []) + [loc_id]
    conn.execute(f"UPDATE locations SET usage_per_hour = ?, counted_at = ?{typical_sql} WHERE id = ?", params)
    db.set_kv(conn, "busy", [*busy, loc_id])
    name = location_name(conn, loc_id)
    db.audit(conn, f"{name} nurse", "Usage changed", f"{name} {cfg['why']}: now using {cfg['usage']} sets an hour.")
    refresh(conn)


def bulk_transfer(conn: sqlite3.Connection) -> None:
    """A scheduled move (theatre list) that must not be mistaken for demand."""
    if db.get_kv(conn, "bulk_done", False):
        raise ActionError("The planned bulk transfer has already been made. Restart the story to undo.")
    src, dst, qty = seed.BULK_FROM, seed.BULK_TO, seed.BULK_QTY
    batch = conn.execute(
        "SELECT * FROM batches WHERE location_id = ? AND qty >= ? ORDER BY expires_at LIMIT 1", (src, qty)
    ).fetchone()
    if batch is None:
        raise ActionError(f"{location_name(conn, src)} has no batch with {qty} sets.")
    now = db.iso(db.now(conn))
    conn.execute("UPDATE batches SET qty = qty - ? WHERE id = ?", (qty, batch["id"]))
    _add_batch(conn, dst, f"{batch['id']}-TH", batch["item"], qty, batch["expires_at"])
    usage = conn.execute("SELECT usage_per_hour FROM locations WHERE id = ?", (src,)).fetchone()[0]
    note = (
        f"Planned for tomorrow's theatre list. Not counted as demand: {location_name(conn, src)} "
        f"still forecasts from its own use ({engine.fmt_rate(usage)} an hour)."
    )
    conn.execute(
        "INSERT INTO transfers (from_id, to_id, batch_id, qty, kind, status, explanation, reasons, donor_check,"
        " expected_minutes, created_at, approved_at, scanned_out_at, scanned_in_at, last_seen_zone, last_seen_at)"
        " VALUES (?, ?, ?, ?, 'planned', 'delivered', ?, '[]', '', ?, ?, ?, ?, ?, ?, ?)",
        (src, dst, batch["id"], qty, note, engine.EXPECTED_RUN_MINUTES, now, now, now, now, location_name(conn, dst), now),
    )
    db.set_kv(conn, "bulk_done", True)
    db.audit(
        conn, "Theatre", "Planned bulk transfer",
        f"{qty} sets, {location_name(conn, src)} to {location_name(conn, dst)}. {note}",
    )
    refresh(conn)


def set_mode(conn: sqlite3.Connection, new_mode: str) -> None:
    if new_mode not in MODES:
        raise ActionError(f"mode must be one of {MODES}")
    if new_mode == mode(conn):
        return
    db.set_kv(conn, "forecast_mode", new_mode)
    label = "AI forecast" if new_mode == "ai" else "simple rule (stock ÷ current usage)"
    db.audit(conn, "Supervisor", "Forecast changed", f"Now using the {label}.")
    # Before anything is delivered, the "without transfer" numbers follow the chosen forecast too.
    delivered = conn.execute("SELECT 1 FROM transfers WHERE kind = 'rescue' AND status = 'delivered'").fetchone()
    if db.get_kv(conn, "baseline") and not delivered:
        save_baseline(conn)
    refresh(conn)
