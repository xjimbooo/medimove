"""ESG scoreboard and reports, all computed from the ledger and transfers (CSV export too)."""

from __future__ import annotations

import csv
import io
from datetime import timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app import clock, forecast, insights, stock
from app.models import AuditLog, Batch, Item, Location, Movement, Transfer, TransferEvent

KG_PER_UNIT = 0.03  # placeholder weight of a consumable with packaging, for the waste figure

LEDGER_CHECK = text(
    """
    WITH led AS (
      SELECT loc, batch_id, SUM(q) q FROM (
        SELECT to_location_id loc, batch_id, qty q FROM movements WHERE to_location_id IS NOT NULL
        UNION ALL SELECT from_location_id, batch_id, -qty FROM movements WHERE from_location_id IS NOT NULL
      ) x GROUP BY 1, 2)
    SELECT count(*) FROM stock_balances b
    FULL JOIN led ON led.loc = b.location_id AND led.batch_id = b.batch_id
    WHERE coalesce(b.qty, 0) <> coalesce(led.q, 0)
    """
)


def esg(session: Session) -> dict[str, Any]:
    rescues = list(session.scalars(select(Transfer).where(Transfer.kind == "rescue")))
    delivered = [t for t in rescues if t.status == "received"]
    rescued_units = sum(t.expiry_rescue or 0 for t in delivered)
    rescued_value = sum((t.item.unit_cost * (t.expiry_rescue or 0) for t in delivered), Decimal(0))

    disposed = session.execute(
        select(func.coalesce(func.sum(Movement.qty), 0), func.coalesce(func.sum(Movement.qty * Item.unit_cost), 0))
        .join(Item, Movement.item_id == Item.id)
        .where(Movement.kind == "dispose")
    ).one()

    outs = insights.outlooks(session)
    wards = {o.row.location.id for o in outs}
    short_wards = {o.row.location.id for o in outs if o.shortfall > 0}
    today = clock.today()
    out_now = sum(1 for r in stock.rows(session) if r.par is not None and r.status(today) == "out")

    scans = session.scalar(select(func.count()).select_from(TransferEvent).where(TransferEvent.kind.in_(("scan_out", "scan_in"))))
    decided = [t for t in rescues if t.decided_by]
    return {
        "environmental": {
            "rescued_units": rescued_units,
            "rescued_value_rm": float(rescued_value),
            "rescued_kg": round(rescued_units * KG_PER_UNIT, 2),
            "disposed_units": int(disposed[0]),
            "disposed_value_rm": float(disposed[1]),
            "expiring_unused_units": sum(o.expiring_unused for o in outs),
        },
        "social": {
            "shortages_avoided": len(delivered),
            "wards_covered": len(wards - short_wards),
            "wards_total": len(wards),
            "out_of_stock_now": out_now,
        },
        "governance": {
            "suggestions_decided": len(decided),
            "suggestions_approved": sum(1 for t in decided if t.status not in ("rejected",)),
            "handovers_scanned": scans,
            "audit_entries": session.scalar(select(func.count()).select_from(AuditLog)),
            "ledger_mismatches": session.scalar(LEDGER_CHECK),
        },
        "assumptions": f"Simulated demo data. Weight is a placeholder: {KG_PER_UNIT} kg per unit.",
    }


# ---------------------------------------------------------------- reports


def stock_value(session: Session) -> list[dict[str, Any]]:
    today = clock.today()
    by_loc: dict[int, dict[str, Any]] = {}
    for r in stock.rows(session):
        if r.location.kind == "transit":
            continue
        d = by_loc.setdefault(r.location.id, {"location": r.location.name, "items": 0, "units": 0,
                                              "value_rm": Decimal(0), "expired_value_rm": Decimal(0)})
        d["items"] += 1
        d["units"] += r.usable(today)
        d["value_rm"] += r.item.unit_cost * r.usable(today)
        d["expired_value_rm"] += r.item.unit_cost * r.expired(today)
    return [{**d, "value_rm": float(d["value_rm"]), "expired_value_rm": float(d["expired_value_rm"])} for d in by_loc.values()]


def usage(session: Session, days: int = 30) -> list[dict[str, Any]]:
    """Units used per location and item over the last `days` days (history plus recorded use)."""
    start, series, _ = forecast.daily_history(session, days)
    locs = {l.id: l.name for l in session.scalars(select(Location))}
    items = {i.id: i for i in session.scalars(select(Item))}
    out = []
    for (loc, item_id), s in series.items():
        units = int(s.sum())
        if units == 0:
            continue
        item = items[item_id]
        out.append({"location": locs[loc], "sku": item.sku, "item": item.name, "units": units,
                    "per_day": round(units / days, 1), "value_rm": float(item.unit_cost * units)})
    return sorted(out, key=lambda r: -r["value_rm"])


def waste(session: Session) -> list[dict[str, Any]]:
    rows = session.execute(
        select(Movement, Item, Batch, Location)
        .join(Item, Movement.item_id == Item.id).join(Batch, Movement.batch_id == Batch.id)
        .join(Location, Movement.from_location_id == Location.id)
        .where(Movement.kind == "dispose").order_by(Movement.occurred_at.desc())
    )
    return [
        {"when": m.occurred_at.isoformat(), "location": l.name, "sku": i.sku, "item": i.name, "lot": b.lot_number,
         "expired_on": b.expires_on.isoformat(), "units": m.qty, "value_rm": float(i.unit_cost * m.qty),
         "reason": m.reason, "by": f"{m.actor_name} ({m.actor_role})"}
        for m, i, b, l in rows
    ]


def transfer_times(session: Session) -> list[dict[str, Any]]:
    out = []
    for t in session.scalars(select(Transfer).where(Transfer.status == "received").order_by(Transfer.id.desc())):
        minutes = (t.received_at - t.scanned_out_at).total_seconds() / 60 if t.scanned_out_at and t.received_at else None
        waited = (t.scanned_out_at - t.decided_at).total_seconds() / 60 if t.scanned_out_at and t.decided_at else None
        out.append({"number": t.number, "kind": t.kind, "item": t.item.name, "units": t.qty,
                    "from": t.from_location.name, "to": t.to_location.name, "runner": t.runner,
                    "approved_to_pickup_min": round(waited, 1) if waited is not None else None,
                    "carry_min": round(minutes, 1) if minutes is not None else None,
                    "rescued_from_expiry": t.expiry_rescue or 0})
    return out


REPORTS = {"stock-value": stock_value, "usage": usage, "waste": waste, "transfers": transfer_times}


def to_csv(rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()
