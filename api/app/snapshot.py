"""Builds the one JSON document the supervisor dashboard renders."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from app import db, engine
from app.services import OPEN_STATUSES, load_locations

# Placeholder assumptions for the ESG card (shown as such on screen).
KG_PER_SET = 0.03
RM_PER_SET = 5


def build(conn: sqlite3.Connection) -> dict[str, Any]:
    now = db.now(conn)
    locations = load_locations(conn)
    names = {l.id: l.name for l in locations}

    transfer_rows = conn.execute("SELECT * FROM transfers ORDER BY id DESC").fetchall()
    incoming = {t["to_id"]: t for t in transfer_rows if t["status"] in OPEN_STATUSES}

    wards: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []
    for loc in locations:
        so = engine.stockout(loc.stock, loc.usage_per_hour, now, loc.next_delivery_at)
        spare = engine.expiry_spare(loc.batches, loc.usage_per_hour, now) if loc.kind == "ward" else {}
        expiring = sum(spare.values())
        health = "critical" if so.shortfall > 0 else "warn" if expiring > 0 else "ok"
        row = conn.execute("SELECT map_x, map_y FROM locations WHERE id = ?", (loc.id,)).fetchone()
        wards.append(
            {
                "id": loc.id,
                "name": loc.name,
                "kind": loc.kind,
                "map_x": row["map_x"],
                "map_y": row["map_y"],
                "stock": round(loc.stock),
                "usage_per_hour": loc.usage_per_hour,
                "usage_per_day": round(loc.usage_per_hour * 24, 1),
                "safe_min": loc.safe_min,
                "counted_at": db.iso(loc.counted_at),
                "next_delivery_at": db.iso(loc.next_delivery_at),
                "runs_out_at": db.iso(so.runs_out_at) if so.runs_out_at else None,
                "hours_left": round(so.hours_left, 1) if so.hours_left is not None else None,
                "shortfall": so.shortfall,
                "expiring_unused": expiring,
                "health": health,
                "batches": [
                    {"id": b.id, "qty": round(b.qty), "expires_at": db.iso(b.expires_at), "spare": spare.get(b.id, 0)}
                    for b in loc.batches
                ],
            }
        )
        on_way = incoming.get(loc.id)
        action = (
            f"Transfer of {on_way['qty']} sets from {names[on_way['from_id']]} is {on_way['status'].replace('_', ' ')}."
            if on_way
            else None
        )
        if so.shortfall > 0:
            alerts.append(
                {
                    "id": f"shortage-{loc.id}",
                    "kind": "shortage",
                    "location_id": loc.id,
                    "title": f"{loc.name} may run out at {engine.fmt_time(so.runs_out_at)}",
                    "detail": (
                        f"{round(loc.stock)} sets left, using {engine.fmt_qty(loc.usage_per_hour)} an hour. "
                        f"Delivery at {engine.fmt_time(loc.next_delivery_at)}: {so.shortfall} sets short. "
                        f"Last counted {engine.fmt_time(loc.counted_at)}."
                    ),
                    "action": action,
                }
            )
        if expiring > 0:
            soonest = min((b for b in loc.batches if spare.get(b.id)), key=lambda b: b.expires_at)
            days = (soonest.expires_at - now).days
            alerts.append(
                {
                    "id": f"expiry-{loc.id}",
                    "kind": "expiry",
                    "location_id": loc.id,
                    "title": f"{loc.name}: {expiring} sets will expire unused",
                    "detail": (
                        f"Batch {soonest.id} has {round(soonest.qty)} sets expiring in {days} days, "
                        f"but the ward uses only {engine.fmt_qty(loc.usage_per_hour * 24)} a day."
                    ),
                    "action": None,
                }
            )

    transfers = []
    for t in transfer_rows:
        st = engine.transfer_state(
            t["status"],
            now,
            db.parse(t["scanned_out_at"]),
            db.parse(t["scanned_in_at"]),
            db.parse(t["last_seen_at"]),
            t["last_seen_zone"],
            t["expected_minutes"],
        )
        transfers.append(
            {
                "id": t["id"],
                "from_id": t["from_id"],
                "from_name": names[t["from_id"]],
                "to_id": t["to_id"],
                "to_name": names[t["to_id"]],
                "batch_id": t["batch_id"],
                "qty": t["qty"],
                "status": t["status"],
                "state": st.state,
                "state_label": st.label,
                "state_detail": st.detail,
                "delayed": st.delayed,
                "explanation": t["explanation"],
                "reasons": json.loads(t["reasons"]),
                "donor_check": t["donor_check"],
                "expiry_rescue": t["expiry_rescue"],
                "created_at": t["created_at"],
                "approved_at": t["approved_at"],
                "scanned_out_at": t["scanned_out_at"],
                "scanned_in_at": t["scanned_in_at"],
                "last_seen_zone": t["last_seen_zone"],
                "last_seen_at": t["last_seen_at"],
            }
        )

    audit = [
        dict(r) for r in conn.execute("SELECT id, at, actor, action, detail FROM audit_log ORDER BY id DESC LIMIT 20")
    ]

    return {
        # Microseconds when this snapshot was built. Clients drop any snapshot older than the one they
        # show, since a WebSocket push and an HTTP response for nearby changes can arrive in either order.
        "rev": time.time_ns() // 1000,
        "now": db.iso(now),
        "item": "IV drip sets",
        "wards": wards,
        "alerts": alerts,
        "recommendation": next((t for t in transfers if t["status"] == "proposed"), None),
        "transfers": transfers,
        "impact": impact(conn, wards, transfers),
        "audit": audit,
    }


def impact(conn: sqlite3.Connection, wards: list[dict], transfers: list[dict]) -> dict[str, Any]:
    baseline = db.get_kv(conn, "baseline")
    ward_rows = [w for w in wards if w["kind"] == "ward"]
    delivered = [t for t in transfers if t["status"] == "delivered"]
    rescued = sum(t["expiry_rescue"] for t in delivered)
    started = [t for t in transfers if t["scanned_out_at"]]
    scans_done = sum(1 for t in started for k in ("scanned_out_at", "scanned_in_at") if t[k])

    comparison = []
    if baseline:
        by_id = {w["id"]: w for w in ward_rows}
        for ward_id, short in baseline["shortfall"].items():
            if short <= 0 or ward_id not in by_id:
                continue
            w = by_id[ward_id]
            before_out = db.parse(baseline["runs_out_at"].get(ward_id))
            after_out = db.parse(w["runs_out_at"])
            comparison += [
                {
                    "measure": f"{w['name']} stock lasts until",
                    "before": engine.fmt_time(before_out) if before_out else "-",
                    "after": engine.fmt_time(after_out) if after_out else "-",
                },
                {
                    "measure": f"Sets short before the {engine.fmt_time(db.parse(w['next_delivery_at']))} delivery",
                    "before": str(short),
                    "after": str(w["shortfall"]),
                },
            ]
        comparison.append(
            {
                "measure": "Sets expected to expire unused",
                "before": str(sum(baseline["expiring"].values())),
                "after": str(sum(w["expiring_unused"] for w in ward_rows)),
            }
        )

    return {
        "environmental": {
            "sets_rescued": rescued,
            "kg_saved": round(rescued * KG_PER_SET, 2),
            "rm_saved": rescued * RM_PER_SET,
        },
        "social": {
            "wards_covered": sum(1 for w in ward_rows if w["shortfall"] == 0),
            "wards_total": len(ward_rows),
        },
        "governance": {
            "approved": sum(1 for t in transfers if t["approved_at"]),
            "handovers_scanned": scans_done,
            "handovers_expected": len(started) * 2,
        },
        "comparison": comparison,
        "assumptions": f"Simulated. {KG_PER_SET} kg and RM {RM_PER_SET} per set are placeholders.",
    }
