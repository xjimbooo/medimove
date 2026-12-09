"""Keeping wards and the store stocked: par levels, alerts, ward top-ups and purchase orders.

Ward top-ups: any ward item below par is topped back up to par from the store (urgent when it is
below min). Purchase orders: the store reorders an item when what it has, plus what is already on
order, won't last the supplier's lead time plus a week of safety stock; it orders up to 30 days.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import clock, stock
from app.ledger import Actor, LedgerError
from app.models import Alert, Item, Location, ParLevel, POLine, PurchaseOrder, StockCount, Supplier, Transfer
from app.operations import audit

SAFETY_DAYS = 7
TARGET_DAYS = 30
OPEN_TRANSFER = ("proposed", "requested", "approved", "in_transit")
OPEN_PO = ("draft", "sent", "partly_received")


def who(actor: Actor) -> str:
    return f"{actor.name} ({actor.role})"


# ---------------------------------------------------------------- par levels


def update_par(session: Session, actor: Actor, par_id: int, min_qty: int, par_qty: int, max_qty: int) -> ParLevel:
    p = session.get(ParLevel, par_id)
    if p is None:
        raise LookupError("Par level not found")
    if not (0 <= min_qty <= par_qty <= max_qty) or par_qty == 0:
        raise LedgerError("Levels must be 0 ≤ min ≤ par ≤ max, and par more than 0.")
    before = (p.min_qty, p.par_qty, p.max_qty)
    p.min_qty, p.par_qty, p.max_qty = min_qty, par_qty, max_qty
    audit(session, actor, "Par level changed", "par_level", p.id, before=before, after=(min_qty, par_qty, max_qty))
    return p


# ---------------------------------------------------------------- ward top-ups


def _incoming(session: Session) -> dict[tuple[int, int], int]:
    """Stock already on its way to each (location, item). MediMove's own suggestions ("proposed")
    don't count: they may be rejected, and they are withdrawn once a top-up covers the need."""
    rows = session.execute(
        select(Transfer.to_location_id, Transfer.item_id, func.sum(Transfer.qty))
        .where(Transfer.status.in_(("requested", "approved", "in_transit")))
        .group_by(Transfer.to_location_id, Transfer.item_id)
    )
    return {(loc, item): int(q) for loc, item, q in rows}


def _promised_from(session: Session, location_id: int) -> dict[int, int]:
    """Stock at a location already promised to transfers that haven't left yet."""
    rows = session.execute(
        select(Transfer.item_id, func.sum(Transfer.qty))
        .where(Transfer.from_location_id == location_id, Transfer.status.in_(("proposed", "requested", "approved")))
        .group_by(Transfer.item_id)
    )
    return {item: int(q) for item, q in rows}


@dataclass
class TopUp:
    location: Location
    item: Item
    on_shelf: int
    min_qty: int
    par_qty: int
    incoming: int
    qty: int  # to send, capped by what the store can spare
    urgent: bool  # below min
    store_short: bool  # the store can't send the full amount

    def to_dict(self) -> dict[str, Any]:
        return {
            "location_id": self.location.id, "location_name": self.location.name,
            "item_id": self.item.id, "sku": self.item.sku, "item_name": self.item.name, "unit": self.item.unit,
            "on_shelf": self.on_shelf, "min_qty": self.min_qty, "par_qty": self.par_qty, "incoming": self.incoming,
            "qty": self.qty, "urgent": self.urgent, "store_short": self.store_short,
        }


def top_up_suggestions(session: Session) -> list[TopUp]:
    today = clock.today()
    store = session.scalars(select(Location).where(Location.kind == "store")).first()
    rows = stock.rows(session)
    store_free = {
        r.item.id: r.usable(today) for r in rows if r.location.kind == "store"
    }
    for item_id, q in _promised_from(session, store.id).items():
        store_free[item_id] = store_free.get(item_id, 0) - q
    incoming = _incoming(session)

    out: list[TopUp] = []
    for r in rows:
        if r.par is None or r.location.kind in ("store", "transit"):
            continue
        have = r.usable(today)
        coming = incoming.get((r.location.id, r.item.id), 0)
        need = r.par.par_qty - have - coming
        if need <= 0:
            continue
        free = max(store_free.get(r.item.id, 0), 0)
        qty = min(need, free)
        out.append(TopUp(r.location, r.item, have, r.par.min_qty, r.par.par_qty, coming, qty,
                         urgent=have + coming < r.par.min_qty, store_short=qty < need))
        store_free[r.item.id] = free - qty
    out.sort(key=lambda t: (not t.urgent, t.on_shelf / max(t.par_qty, 1)))
    return out


def create_top_ups(session: Session, actor: Actor, lines: list[tuple[int, int, int]]) -> list[Transfer]:
    """Approved store-to-ward transfers for runners, one per (location, item, qty)."""
    from app import transfers as tr

    store = session.scalars(select(Location).where(Location.kind == "store")).first()
    made = []
    for location_id, item_id, qty in lines:
        if qty <= 0:
            continue
        t = tr.create(session, actor, from_location_id=store.id, to_location_id=location_id, item_id=item_id,
                      qty=qty, reason="Top-up to par", kind="top_up")
        tr.approve(session, actor, t.id, "Top-up to par")
        made.append(t)
    if not made:
        raise LedgerError("Choose at least one top-up.")
    return made


# ---------------------------------------------------------------- purchase orders


@dataclass
class Reorder:
    item: Item
    supplier: Supplier | None
    daily_use: float
    in_store: int
    on_order: int
    reorder_point: int
    qty: int

    def to_dict(self) -> dict[str, Any]:
        days = (self.in_store + self.on_order) / self.daily_use if self.daily_use else None
        return {
            "item_id": self.item.id, "sku": self.item.sku, "item_name": self.item.name, "unit": self.item.unit,
            "supplier_id": self.supplier.id if self.supplier else None,
            "supplier_name": self.supplier.name if self.supplier else None,
            "lead_time_days": self.supplier.lead_time_days if self.supplier else None,
            "daily_use": round(self.daily_use, 1), "in_store": self.in_store, "on_order": self.on_order,
            "days_covered": round(days, 1) if days is not None else None,
            "reorder_point": self.reorder_point, "qty": self.qty,
            "unit_cost": float(self.item.unit_cost), "value_rm": float(self.item.unit_cost * self.qty),
        }


def _on_order(session: Session) -> dict[int, int]:
    rows = session.execute(
        select(POLine.item_id, func.sum(POLine.qty_ordered - POLine.qty_received))
        .join(PurchaseOrder)
        .where(PurchaseOrder.status.in_(OPEN_PO))
        .group_by(POLine.item_id)
    )
    return {item: max(int(q), 0) for item, q in rows}


def reorder_suggestions(session: Session) -> list[Reorder]:
    today = clock.today()
    daily = dict(
        session.execute(select(ParLevel.item_id, func.sum(ParLevel.typical_daily_use)).group_by(ParLevel.item_id)).all()
    )
    store_qty: dict[int, int] = {}
    for r in stock.rows(session):
        if r.location.kind == "store":
            store_qty[r.item.id] = store_qty.get(r.item.id, 0) + r.usable(today)
    on_order = _on_order(session)

    out = []
    for item in session.scalars(select(Item).where(Item.active).order_by(Item.sku)):
        use = float(daily.get(item.id) or Decimal(0))
        if use <= 0:
            continue
        supplier = item.default_supplier
        lead = supplier.lead_time_days if supplier else 7
        have, coming = store_qty.get(item.id, 0), on_order.get(item.id, 0)
        point = math.ceil(use * (lead + SAFETY_DAYS))
        if have + coming >= point:
            continue
        qty = math.ceil(use * TARGET_DAYS - have - coming)
        out.append(Reorder(item, supplier, use, have, coming, point, qty))
    return out


def create_po(session: Session, actor: Actor, supplier_id: int, lines: list[tuple[int, int]], note: str | None) -> PurchaseOrder:
    supplier = session.get(Supplier, supplier_id)
    if supplier is None:
        raise LedgerError("Supplier not found.")
    if not lines:
        raise LedgerError("A purchase order needs at least one line.")
    po = PurchaseOrder(supplier_id=supplier.id, status="draft", note=note, created_by=who(actor), created_at=clock.now())
    session.add(po)
    session.flush()
    for item_id, qty in lines:
        item = session.get(Item, item_id)
        if item is None or qty <= 0:
            raise LedgerError("Each line needs an item and a quantity above zero.")
        session.add(POLine(po_id=po.id, item_id=item.id, qty_ordered=qty, qty_received=0, unit_cost=item.unit_cost))
    session.flush()
    audit(session, actor, "Purchase order drafted", "purchase_order", po.id, number=po.number, supplier=supplier.name)
    return po


def send_po(session: Session, actor: Actor, po_id: int) -> PurchaseOrder:
    po = _po(session, po_id)
    if po.status != "draft":
        raise LedgerError(f"{po.number} is {po.status.replace('_', ' ')}; only drafts can be sent.")
    from datetime import timedelta

    po.status = "sent"
    po.sent_at = clock.now()
    po.expected_on = clock.today() + timedelta(days=po.supplier.lead_time_days)
    audit(session, actor, "Purchase order sent", "purchase_order", po.id, number=po.number, expected_on=str(po.expected_on))
    return po


def cancel_po(session: Session, actor: Actor, po_id: int) -> PurchaseOrder:
    po = _po(session, po_id)
    if po.status not in ("draft", "sent"):
        raise LedgerError(f"{po.number} is {po.status.replace('_', ' ')}; it can't be cancelled.")
    po.status = "cancelled"
    audit(session, actor, "Purchase order cancelled", "purchase_order", po.id, number=po.number)
    return po


def _po(session: Session, po_id: int) -> PurchaseOrder:
    po = session.get(PurchaseOrder, po_id)
    if po is None:
        raise LookupError("Purchase order not found")
    return po


def record_po_receipt(session: Session, po: PurchaseOrder, line: POLine, qty: int) -> str | None:
    """Count a received quantity against a PO line; returns a warning if more arrived than ordered."""
    line.qty_received += qty
    remaining = [l.qty_ordered - l.qty_received for l in po.lines]
    po.status = "received" if all(r <= 0 for r in remaining) else "partly_received"
    if line.qty_received > line.qty_ordered:
        return f"{line.item.name}: received {line.qty_received}, ordered {line.qty_ordered}."
    return None


def po_dict(po: PurchaseOrder) -> dict[str, Any]:
    return {
        "id": po.id, "number": po.number, "status": po.status,
        "supplier_id": po.supplier_id, "supplier_name": po.supplier.name,
        "note": po.note, "created_by": po.created_by, "created_at": po.created_at.isoformat(),
        "sent_at": po.sent_at.isoformat() if po.sent_at else None,
        "expected_on": po.expected_on.isoformat() if po.expected_on else None,
        "value_rm": float(sum((l.unit_cost * l.qty_ordered for l in po.lines), Decimal(0))),
        "lines": [
            {
                "id": l.id, "item_id": l.item_id, "sku": l.item.sku, "item_name": l.item.name, "unit": l.item.unit,
                "qty_ordered": l.qty_ordered, "qty_received": l.qty_received, "unit_cost": float(l.unit_cost),
            }
            for l in po.lines
        ],
    }


# ---------------------------------------------------------------- alerts


def refresh_alerts(session: Session) -> None:
    """Open an alert for every current problem and close those that are gone. Idempotent."""
    today = clock.today()
    now = clock.now()
    want: dict[str, tuple[str, int | None, int | None, str]] = {}
    for r in stock.rows(session):
        if r.location.kind == "transit":
            continue
        st = r.status(today)
        where, what = r.location.name, r.item.name
        if st in ("out", "low"):
            msg = (f"{what} has run out at {where}." if st == "out"
                   else f"{what} at {where}: {r.usable(today)} left, below the minimum of {r.par.min_qty}.")
            want[f"{st}:{r.location.id}:{r.item.id}"] = (st, r.location.id, r.item.id, msg)
        if r.expired(today) > 0:
            want[f"expired:{r.location.id}:{r.item.id}"] = (
                "expired", r.location.id, r.item.id, f"{r.expired(today)} {r.item.unit} of {what} at {where} have expired.")
        if r.expiring(today) > 0:
            want[f"expiring:{r.location.id}:{r.item.id}"] = (
                "expiring", r.location.id, r.item.id,
                f"{r.expiring(today)} {r.item.unit} of {what} at {where} expire within 30 days.")
    for s in reorder_suggestions(session):
        want[f"reorder:{s.item.id}"] = ("reorder", None, s.item.id,
                                         f"Reorder {s.item.name}: the store has {s.in_store}, enough for "
                                         f"{(s.in_store + s.on_order) / s.daily_use:.0f} days.")
    for c in session.scalars(select(StockCount).where(StockCount.status == "submitted")):
        want[f"count:{c.id}"] = ("count_variance", c.location_id, None,
                                 f"{c.number} at {c.location.name} has differences to approve.")

    open_ = {a.key: a for a in session.scalars(select(Alert).where(Alert.resolved_at.is_(None)))}
    for key, a in open_.items():
        if key not in want:
            a.resolved_at = now
    for key, (kind, loc, item, msg) in want.items():
        if key in open_:
            open_[key].message = msg
            continue
        existing = session.scalars(select(Alert).where(Alert.key == key)).first()
        if existing:  # came back after being resolved
            existing.resolved_at, existing.opened_at, existing.message = None, now, msg
        else:
            session.add(Alert(key=key, kind=kind, location_id=loc, item_id=item, message=msg, opened_at=now))
    session.flush()


def alert_dict(a: Alert) -> dict[str, Any]:
    return {
        "id": a.id, "kind": a.kind, "location_id": a.location_id, "item_id": a.item_id, "message": a.message,
        "opened_at": a.opened_at.isoformat(), "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
    }
