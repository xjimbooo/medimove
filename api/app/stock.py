"""Read side: stock per location and item, with a status, built from balances and par levels."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock
from app.config import settings
from app.models import Batch, Item, Location, ParLevel, StockBalance

# Worst first: a row shows the first status that applies.
STATUSES = ("out", "expired", "low", "expiring", "overstock", "good")


@dataclass
class Row:
    """One item at one location."""

    location: Location
    item: Item
    par: ParLevel | None
    batches: list[tuple[Batch, int]] = field(default_factory=list)

    def usable(self, today: date) -> int:
        return sum(q for b, q in self.batches if b.expires_on >= today)

    def expired(self, today: date) -> int:
        return sum(q for b, q in self.batches if b.expires_on < today)

    def expiring(self, today: date) -> int:
        soon = today + timedelta(days=settings.expiring_days)
        return sum(q for b, q in self.batches if today <= b.expires_on <= soon)

    def status(self, today: date) -> str:
        usable = self.usable(today)
        if self.par is not None and usable == 0:
            return "out"
        if self.expired(today) > 0:
            return "expired"
        if self.par is not None and usable < self.par.min_qty:
            return "low"
        if self.expiring(today) > 0:
            return "expiring"
        if self.par is not None and usable > self.par.max_qty:
            return "overstock"
        return "good"

    def to_dict(self, today: date) -> dict[str, Any]:
        usable = self.usable(today)
        par = self.par
        return {
            "location_id": self.location.id,
            "location_code": self.location.code,
            "location_name": self.location.name,
            "location_kind": self.location.kind,
            "item_id": self.item.id,
            "sku": self.item.sku,
            "item_name": self.item.name,
            "category": self.item.category,
            "unit": self.item.unit,
            "qty": usable,
            "expired_qty": self.expired(today),
            "expiring_qty": self.expiring(today),
            "min_qty": par.min_qty if par else None,
            "par_qty": par.par_qty if par else None,
            "max_qty": par.max_qty if par else None,
            "typical_daily_use": float(par.typical_daily_use) if par else None,
            "days_of_stock": round(usable / float(par.typical_daily_use), 1)
            if par and par.typical_daily_use
            else None,
            "status": self.status(today),
            "value_rm": float(self.item.unit_cost * usable),
            "batches": [
                {
                    "batch_id": b.id,
                    "lot_number": b.lot_number,
                    "expires_on": b.expires_on.isoformat(),
                    "qty": q,
                    "days_to_expiry": (b.expires_on - today).days,
                }
                for b, q in sorted(self.batches, key=lambda x: x[0].expires_on)
            ],
        }


def rows(session: Session, location_id: int | None = None, item_id: int | None = None) -> list[Row]:
    """Every (location, item) pair that has stock or a par level, with its batches."""
    locs = {l.id: l for l in session.scalars(select(Location))}
    items = {i.id: i for i in session.scalars(select(Item))}
    par_q = select(ParLevel)
    bal_q = select(StockBalance, Batch).join(Batch, StockBalance.batch_id == Batch.id).where(StockBalance.qty > 0)
    if location_id is not None:
        par_q = par_q.where(ParLevel.location_id == location_id)
        bal_q = bal_q.where(StockBalance.location_id == location_id)
    if item_id is not None:
        par_q = par_q.where(ParLevel.item_id == item_id)
        bal_q = bal_q.where(StockBalance.item_id == item_id)

    out: dict[tuple[int, int], Row] = {}
    for p in session.scalars(par_q):
        out[(p.location_id, p.item_id)] = Row(locs[p.location_id], items[p.item_id], p)
    for bal, batch in session.execute(bal_q):
        key = (bal.location_id, bal.item_id)
        if key not in out:
            out[key] = Row(locs[bal.location_id], items[bal.item_id], None)
        out[key].batches.append((batch, bal.qty))
    return sorted(out.values(), key=lambda r: (r.location.id, r.item.sku))


def summary(session: Session) -> dict[str, Any]:
    today = clock.today()
    all_rows = rows(session)
    counts: dict[str, int] = defaultdict(int)
    for r in all_rows:
        counts[r.status(today)] += 1
    value = sum((r.item.unit_cost * r.usable(today) for r in all_rows), Decimal(0))
    expired_value = sum((r.item.unit_cost * r.expired(today) for r in all_rows), Decimal(0))
    return {
        "items": len({r.item.id for r in all_rows}),
        "locations": len({r.location.id for r in all_rows if r.location.kind != "transit"}),
        "in_transit_qty": sum(r.usable(today) for r in all_rows if r.location.kind == "transit"),
        "stock_value_rm": float(value),
        "expired_value_rm": float(expired_value),
        "status_counts": {s: counts.get(s, 0) for s in STATUSES},
        "expiring_days": settings.expiring_days,
    }
