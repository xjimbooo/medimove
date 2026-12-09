"""Stock counts: compare the shelf with the record and correct the record.

Starting a count snapshots what the record says for every lot at the location. Staff enter what
they find. Small differences (within tolerance) are corrected straight away; bigger ones wait for
a supervisor, because they may mean theft, waste or a process problem worth looking into.
Corrections are "count" movements in the ledger, applied to the balance as it is when approved.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, ledger
from app.ledger import Actor, LedgerError
from app.models import CountLine, Location, StockBalance, StockCount
from app.operations import audit

TOLERANCE_UNITS = 2
TOLERANCE_SHARE = 0.05  # 5% of what the record says


def who(actor: Actor) -> str:
    return f"{actor.name} ({actor.role})"


def _count(session: Session, count_id: int) -> StockCount:
    c = session.get(StockCount, count_id)
    if c is None:
        raise LookupError("Count not found")
    return c


def within_tolerance(expected: int, counted: int) -> bool:
    return abs(counted - expected) <= max(TOLERANCE_UNITS, expected * TOLERANCE_SHARE)


def start(session: Session, actor: Actor, location_id: int) -> StockCount:
    loc = session.get(Location, location_id)
    if loc is None or loc.kind == "transit":
        raise LedgerError("Choose a real location to count.")
    open_ = session.scalars(
        select(StockCount).where(StockCount.location_id == loc.id, StockCount.status.in_(("open", "submitted")))
    ).first()
    if open_:
        raise LedgerError(f"{open_.number} at {loc.name} is still {open_.status}. Finish it first.")
    c = StockCount(location_id=loc.id, status="open", started_by=who(actor), started_at=clock.now())
    session.add(c)
    session.flush()
    for bal in session.scalars(select(StockBalance).where(StockBalance.location_id == loc.id, StockBalance.qty > 0)):
        session.add(CountLine(count_id=c.id, item_id=bal.item_id, batch_id=bal.batch_id, expected_qty=bal.qty))
    session.flush()
    audit(session, actor, "Stock count started", "stock_count", c.id, number=c.number, location=loc.name)
    return c


def save(session: Session, actor: Actor, count_id: int, counted: dict[int, int | None]) -> StockCount:
    c = _count(session, count_id)
    if c.status != "open":
        raise LedgerError(f"{c.number} is {c.status}; it can't be changed.")
    for line in c.lines:
        if line.id in counted:
            q = counted[line.id]
            if q is not None and q < 0:
                raise LedgerError("Counts can't be negative.")
            line.counted_qty = q
    return c


def submit(session: Session, actor: Actor, count_id: int) -> StockCount:
    c = _count(session, count_id)
    if c.status != "open":
        raise LedgerError(f"{c.number} is {c.status}.")
    missing = [l for l in c.lines if l.counted_qty is None]
    if missing:
        raise LedgerError(f"{len(missing)} lot(s) not counted yet. Enter 0 for any lot you can't find.")
    c.status = "submitted"
    c.submitted_by, c.submitted_at = who(actor), clock.now()
    if all(within_tolerance(l.expected_qty, l.counted_qty) for l in c.lines):
        _apply(session, actor, c, note=f"All differences within tolerance (±{TOLERANCE_UNITS} or {TOLERANCE_SHARE:.0%}).")
    audit(session, actor, "Stock count submitted", "stock_count", c.id, number=c.number, status=c.status)
    return c


def approve(session: Session, actor: Actor, count_id: int, note: str | None) -> StockCount:
    c = _count(session, count_id)
    if c.status != "submitted":
        raise LedgerError(f"{c.number} is {c.status}, not waiting for approval.")
    _apply(session, actor, c, note=note)
    return c


def reject(session: Session, actor: Actor, count_id: int, note: str | None) -> StockCount:
    c = _count(session, count_id)
    if c.status != "submitted":
        raise LedgerError(f"{c.number} is {c.status}, not waiting for approval.")
    if not (note or "").strip():
        raise LedgerError("Say why (for example, recount the IV sets) so the ward knows what to do.")
    c.status = "rejected"
    c.decided_by, c.decided_at, c.note = who(actor), clock.now(), note
    audit(session, actor, "Stock count rejected", "stock_count", c.id, number=c.number, note=note)
    return c


def _apply(session: Session, actor: Actor, c: StockCount, note: str | None) -> None:
    """Post a count movement for every lot that differs, then close the count."""
    for line in c.lines:
        delta = line.counted_qty - line.expected_qty
        if delta == 0:
            continue
        if delta < 0:
            bal = session.scalars(
                select(StockBalance).where(StockBalance.location_id == c.location_id, StockBalance.batch_id == line.batch_id)
            ).first()
            take = min(-delta, bal.qty if bal else 0)  # stock used since the count started is already gone
            if take > 0:
                ledger.post(session, kind="count", batch_id=line.batch_id, qty=take, actor=actor,
                            from_location_id=c.location_id, reference=c.number,
                            reason=f"Stock count {c.number}: {line.counted_qty} found, record said {line.expected_qty}")
        else:
            ledger.post(session, kind="count", batch_id=line.batch_id, qty=delta, actor=actor,
                        to_location_id=c.location_id, reference=c.number,
                        reason=f"Stock count {c.number}: {line.counted_qty} found, record said {line.expected_qty}")
    c.status = "approved"
    c.decided_by, c.decided_at, c.note = who(actor), clock.now(), note
    audit(session, actor, "Stock count approved", "stock_count", c.id, number=c.number, note=note)


def to_dict(c: StockCount) -> dict[str, Any]:
    lines = []
    for l in c.lines:
        diff = None if l.counted_qty is None else l.counted_qty - l.expected_qty
        lines.append({
            "id": l.id, "item_id": l.item_id, "sku": l.item.sku, "item_name": l.item.name, "unit": l.item.unit,
            "batch_id": l.batch_id, "lot_number": l.batch.lot_number, "expires_on": l.batch.expires_on.isoformat(),
            "expected_qty": l.expected_qty, "counted_qty": l.counted_qty, "difference": diff,
            "value_rm": float(l.item.unit_cost * diff) if diff else 0.0,
            "within_tolerance": None if diff is None else within_tolerance(l.expected_qty, l.counted_qty),
        })
    return {
        "id": c.id, "number": c.number, "status": c.status,
        "location_id": c.location_id, "location_name": c.location.name,
        "started_by": c.started_by, "started_at": c.started_at.isoformat(),
        "submitted_by": c.submitted_by, "submitted_at": c.submitted_at.isoformat() if c.submitted_at else None,
        "decided_by": c.decided_by, "decided_at": c.decided_at.isoformat() if c.decided_at else None,
        "note": c.note,
        "counted": sum(1 for l in c.lines if l.counted_qty is not None),
        "lines_total": len(c.lines),
        "difference_value_rm": round(sum(x["value_rm"] for x in lines), 2),
        "lines": lines,
    }
