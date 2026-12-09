"""What will happen next on each ward: run out before the next top-up? stock that will expire unused?

Use per hour until the next top-up (07:00) comes from the chosen forecast:
- simple rule: recent use continues (the last 6 hours if enough was recorded, else the 7-day average);
- AI forecast: the model's expected use for today, raised when the last 6 hours show a surge. Surges
  in the history ease off, so the model is lifted by the surge to the power 0.6, not fully.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import clock, forecast, stock
from app.models import Movement, Setting, Transfer

TOPUP_HOUR = 7  # the nightly top-up arrives at 07:00
SURGE_WINDOW_HOURS = 6
SURGE_EVIDENCE = 3  # units used in the window before a surge counts
MODES = ("ai", "simple")


def mode(session: Session) -> str:
    s = session.get(Setting, "forecast_mode")
    return (s.value or {}).get("mode", "ai") if s else "ai"


def set_mode(session: Session, value: str) -> None:
    if value not in MODES:
        raise ValueError(value)
    s = session.get(Setting, "forecast_mode")
    if s is None:
        session.add(Setting(key="forecast_mode", value={"mode": value}))
    else:
        s.value = {"mode": value}


def next_topup(now: datetime) -> datetime:
    t = now.replace(hour=TOPUP_HOUR, minute=0, second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


@dataclass
class Outlook:
    row: stock.Row
    stock: int
    incoming: int
    rate_per_hour: float
    daily_rate: float  # long-run use per day (for expiry)
    hours_to_topup: float
    need: float
    shortfall: int
    runs_out_at: datetime | None
    spare: dict[int, int] = field(default_factory=dict)  # batch id -> units that will expire unused
    surge: float | None = None  # observed / expected in the last 6 hours
    method: str = "ai"

    @property
    def expiring_unused(self) -> int:
        return sum(self.spare.values())

    def to_dict(self) -> dict[str, Any]:
        r = self.row
        return {
            "location_id": r.location.id, "location_name": r.location.name,
            "item_id": r.item.id, "sku": r.item.sku, "item_name": r.item.name, "unit": r.item.unit,
            "stock": self.stock, "incoming": self.incoming, "min_qty": r.par.min_qty if r.par else None,
            "rate_per_hour": round(self.rate_per_hour, 2), "daily_rate": round(self.daily_rate, 1),
            "hours_to_topup": round(self.hours_to_topup, 1), "need": round(self.need, 1), "shortfall": self.shortfall,
            "runs_out_at": self.runs_out_at.isoformat() if self.runs_out_at else None,
            "expiring_unused": self.expiring_unused, "surge": round(self.surge, 1) if self.surge else None,
            "method": self.method,
            "batches": [
                {"batch_id": b.id, "lot_number": b.lot_number, "expires_on": b.expires_on.isoformat(), "qty": q,
                 "spare": self.spare.get(b.id, 0)}
                for b, q in sorted(r.batches, key=lambda x: x[0].expires_on)
            ],
        }


def _recent_use(session: Session, since: datetime) -> dict[tuple[int, int], int]:
    rows = session.execute(
        select(Movement.from_location_id, Movement.item_id, func.sum(Movement.qty))
        .where(Movement.kind == "use", Movement.occurred_at >= since)
        .group_by(Movement.from_location_id, Movement.item_id)
    )
    return {(loc, item): int(q) for loc, item, q in rows}


def _incoming(session: Session) -> dict[tuple[int, int], int]:
    rows = session.execute(
        select(Transfer.to_location_id, Transfer.item_id, func.sum(Transfer.qty))
        .where(Transfer.status.in_(("approved", "in_transit")))
        .group_by(Transfer.to_location_id, Transfer.item_id)
    )
    return {(loc, item): int(q) for loc, item, q in rows}


def expiry_spare(batches, daily_rate: float, today) -> dict[int, int]:
    """Units of each lot that will expire before they are used, earliest expiry used first."""
    spare, used_before = {}, 0.0
    for b, q in sorted(batches, key=lambda x: x[0].expires_on):
        days = max((b.expires_on - today).days, 0)
        capacity = daily_rate * days - used_before
        use = min(max(capacity, 0.0), q)
        spare[b.id] = max(0, math.floor(q - use + 1e-9))
        used_before += use
    return spare


def outlooks(session: Session, method: str | None = None) -> list[Outlook]:
    """One outlook per ward-type location and item with a par level."""
    method = method or mode(session)
    now, today = clock.now(), clock.today()
    hours = (next_topup(now) - now).total_seconds() / 3600
    rows = [r for r in stock.rows(session) if r.par is not None and r.location.kind not in ("store", "transit")]
    fc = forecast.get(session)
    daily = fc.daily([(r.location.id, r.item.id) for r in rows]) if method == "ai" else {}
    recent = _recent_use(session, now - timedelta(hours=SURGE_WINDOW_HOURS))
    incoming = _incoming(session)

    out = []
    for r in rows:
        key = (r.location.id, r.item.id)
        avg7 = fc.recent(key)[0] or float(r.par.typical_daily_use)
        seen = recent.get(key, 0)
        surge = None
        if method == "ai":
            base_day = float(daily[key][0]) if key in daily else avg7
            per_hour = base_day / 24
            if seen >= SURGE_EVIDENCE and per_hour > 0:
                surge = (seen / SURGE_WINDOW_HOURS) / per_hour
                if surge > 1:
                    per_hour *= surge**0.6
            long_run = float(daily[key].mean()) if key in daily else avg7
        else:
            per_hour = seen / SURGE_WINDOW_HOURS if seen >= SURGE_EVIDENCE else avg7 / 24
            long_run = avg7
            if seen >= SURGE_EVIDENCE:
                surge = per_hour / max(avg7 / 24, 1e-6)
        have = r.usable(today)
        coming = incoming.get(key, 0)
        need = per_hour * hours
        shortfall = max(0, math.ceil(need - have - coming - 1e-9))
        runs_out = now + timedelta(hours=have / per_hour) if per_hour > 0 else None
        spare = expiry_spare([(b, q) for b, q in r.batches if b.expires_on >= today], long_run, today)
        out.append(Outlook(r, have, coming, per_hour, long_run, hours, need, shortfall, runs_out, spare, surge, method))
    return out


def model_info(session: Session) -> dict[str, Any]:
    m = forecast.get(session).metrics
    return {
        "mode": mode(session),
        "model_mae": round(m.model_mae, 2),
        "simple_mae": round(m.simple_mae, 2),
        "improvement_pct": round(100 * (1 - m.model_mae / m.simple_mae), 1) if m.simple_mae else None,
        "series": m.series, "train_rows": m.train_rows, "test_days": m.test_days, "history_days": m.history_days,
        "simulated": True,
    }
