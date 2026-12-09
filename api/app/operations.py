"""Everyday stock operations: receive, issue, use, adjust, dispose. All go through the ledger.

Picking is earliest-expiry-first (FEFO), and expired stock is never issued or used: it can only
be disposed of. Each function leaves committing to the caller, so a failure changes nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, ledger
from app.ledger import Actor, LedgerError
from app.models import AuditLog, Batch, Item, Location, Movement, Receipt, ReceiptLine, StockBalance, Supplier

# A delivery expiring sooner than this is accepted, but flagged so the storekeeper can query it.
SHORT_DATED_DAYS = 90


def audit(session: Session, actor: Actor, action: str, entity: str, entity_id: int | None, **detail: Any) -> None:
    session.add(
        AuditLog(
            at=clock.now(), actor_role=actor.role, actor_name=actor.name,
            action=action, entity=entity, entity_id=entity_id, detail=detail,
        )
    )


def _get(session: Session, model, id_: int, what: str):
    obj = session.get(model, id_)
    if obj is None:
        raise LedgerError(f"{what} {id_} not found.")
    return obj


# ---------------------------------------------------------------- receive


@dataclass
class ReceiveLine:
    item_id: int
    lot_number: str
    expires_on: date
    qty: int
    po_line_id: int | None = None


def receive(
    session: Session,
    actor: Actor,
    supplier_id: int,
    location_id: int,
    lines: list[ReceiveLine],
    reference: str | None = None,
    po_id: int | None = None,
) -> tuple[Receipt, list[str]]:
    """Record a delivery: one receipt, a batch per lot (new or existing), one movement per line.
    Against a purchase order, each line counts towards its PO line."""
    from app.models import POLine, PurchaseOrder
    from app.replenishment import record_po_receipt

    supplier = _get(session, Supplier, supplier_id, "Supplier")
    location = _get(session, Location, location_id, "Location")
    if not lines:
        raise LedgerError("A delivery needs at least one line.")
    po = None
    if po_id is not None:
        po = _get(session, PurchaseOrder, po_id, "Purchase order")
        if po.status not in ("sent", "partly_received"):
            raise LedgerError(f"{po.number} is {po.status.replace('_', ' ')}; deliveries are received against sent orders.")
        if po.supplier_id != supplier.id:
            raise LedgerError(f"{po.number} is with {po.supplier.name}, not {supplier.name}.")
    today = clock.today()
    warnings: list[str] = []

    receipt = Receipt(
        supplier_id=supplier.id, location_id=location.id, reference=(reference or "").strip() or None,
        po_id=po.id if po else None,
        received_by_role=actor.role, received_by_name=actor.name, received_at=clock.now(),
    )
    session.add(receipt)
    session.flush()

    for n, line in enumerate(lines, 1):
        item = _get(session, Item, line.item_id, "Item")
        lot = line.lot_number.strip()
        if not lot:
            raise LedgerError(f"Line {n} ({item.name}): enter the lot number from the box.")
        if line.expires_on <= today:
            raise LedgerError(f"Line {n} ({item.name}, lot {lot}): already expired on {line.expires_on}. Don't accept it.")
        batch = session.scalars(select(Batch).where(Batch.item_id == item.id, Batch.lot_number == lot)).first()
        if batch is None:
            batch = Batch(item_id=item.id, lot_number=lot, expires_on=line.expires_on, supplier_id=supplier.id, received_on=today)
            session.add(batch)
            session.flush()
        elif batch.expires_on != line.expires_on:
            raise LedgerError(
                f"Line {n} ({item.name}): lot {lot} is already recorded with expiry {batch.expires_on}, "
                f"not {line.expires_on}. Check the label."
            )
        days = (line.expires_on - today).days
        if days < SHORT_DATED_DAYS:
            warnings.append(f"{item.name}, lot {lot}: short-dated, expires in {days} days.")
        movement = ledger.post(
            session, kind="receive", batch_id=batch.id, qty=line.qty, actor=actor,
            to_location_id=location.id, reference=receipt.number,
            reason=f"Delivery from {supplier.name}" + (f", note {receipt.reference}" if receipt.reference else ""),
        )
        po_line = None
        if po is not None:
            po_line = next((l for l in po.lines if l.id == line.po_line_id), None) or next(
                (l for l in po.lines if l.item_id == item.id), None
            )
            if po_line is None or po_line.item_id != item.id:
                raise LedgerError(f"Line {n}: {item.name} is not on {po.number}.")
            warn = record_po_receipt(session, po, po_line, line.qty)
            if warn:
                warnings.append(f"Over-delivery on {po.number}: {warn}")
        session.add(ReceiptLine(receipt_id=receipt.id, batch_id=batch.id, qty=line.qty, movement_id=movement.id,
                                po_line_id=po_line.id if po_line else None))

    session.flush()
    audit(session, actor, "Received delivery", "receipt", receipt.id, number=receipt.number,
          supplier=supplier.name, lines=len(lines), warnings=warnings)
    return receipt, warnings


# ---------------------------------------------------------------- picking (FEFO)


def _usable(session: Session, location_id: int, item_id: int) -> list[StockBalance]:
    today = clock.today()
    return [b for b in ledger.fefo_batches(session, location_id, item_id) if b.batch.expires_on >= today]


def _pick(session: Session, location: Location, item: Item, qty: int) -> list[tuple[Batch, int]]:
    """Which batches to take qty from, earliest expiry first, skipping expired stock."""
    if qty <= 0:
        raise LedgerError("Quantity must be more than zero.")
    usable = _usable(session, location.id, item.id)
    have = sum(b.qty for b in usable)
    if have < qty:
        raise LedgerError(f"Only {have} usable {item.name} at {location.name}; can't take {qty}.")
    picks, left = [], qty
    for bal in usable:
        take = min(bal.qty, left)
        picks.append((bal.batch, take))
        left -= take
        if left == 0:
            break
    return picks


# ---------------------------------------------------------------- issue and use


def issue(
    session: Session, actor: Actor, from_location_id: int, to_location_id: int, item_id: int, qty: int,
    reference: str | None = None,
) -> list[Movement]:
    """Store to ward (or other unit). Ward-to-ward moves are transfers, with their own approval flow."""
    src = _get(session, Location, from_location_id, "Location")
    dst = _get(session, Location, to_location_id, "Location")
    item = _get(session, Item, item_id, "Item")
    if src.kind != "store":
        raise LedgerError(f"Issues go out from the central store. Moving stock out of {src.name} is a transfer.")
    moves = [
        ledger.post(session, kind="issue", batch_id=batch.id, qty=q, actor=actor, from_location_id=src.id,
                    to_location_id=dst.id, reference=reference, reason=f"Issued to {dst.name}")
        for batch, q in _pick(session, src, item, qty)
    ]
    audit(session, actor, "Issued stock", "item", item.id, to=dst.name, qty=qty, batches=[m.batch_id for m in moves])
    return moves


def use(
    session: Session, actor: Actor, location_id: int, item_id: int, qty: int, batch_id: int | None = None,
) -> list[Movement]:
    """Stock used on patients. With a scanned batch, that batch; otherwise earliest expiry first."""
    loc = _get(session, Location, location_id, "Location")
    item = _get(session, Item, item_id, "Item")
    if batch_id is not None:
        batch = _get(session, Batch, batch_id, "Batch")
        if batch.item_id != item.id:
            raise LedgerError(f"Lot {batch.lot_number} is not {item.name}.")
        if batch.expires_on < clock.today():
            raise LedgerError(f"Lot {batch.lot_number} expired on {batch.expires_on}. Don't use it; dispose of it.")
        picks = [(batch, qty)]
    else:
        picks = _pick(session, loc, item, qty)
    return [
        ledger.post(session, kind="use", batch_id=b.id, qty=q, actor=actor, from_location_id=loc.id,
                    reason=f"Used at {loc.name}")
        for b, q in picks
    ]


# ---------------------------------------------------------------- corrections


def _reason(reason: str | None) -> str:
    text = (reason or "").strip()
    if len(text) < 3:
        raise LedgerError("Give a reason (at least a few words) so the change can be checked later.")
    return text


def adjust(
    session: Session, actor: Actor, location_id: int, batch_id: int, delta: int, reason: str | None,
) -> Movement:
    """Correct a balance up (found stock) or down (missing, damaged). Always with a reason."""
    loc = _get(session, Location, location_id, "Location")
    batch = _get(session, Batch, batch_id, "Batch")
    why = _reason(reason)
    if delta == 0:
        raise LedgerError("An adjustment needs a quantity other than zero.")
    m = ledger.post(
        session, kind="adjust", batch_id=batch.id, qty=abs(delta), actor=actor, reason=why,
        to_location_id=loc.id if delta > 0 else None, from_location_id=loc.id if delta < 0 else None,
    )
    audit(session, actor, "Adjusted stock", "batch", batch.id, location=loc.name, delta=delta, reason=why)
    return m


def dispose(
    session: Session, actor: Actor, location_id: int, batch_id: int, qty: int | None, reason: str | None,
) -> Movement:
    """Throw stock away (expired, damaged). Without qty, disposes of the whole batch at that location."""
    loc = _get(session, Location, location_id, "Location")
    batch = _get(session, Batch, batch_id, "Batch")
    why = _reason(reason)
    if qty is None:
        bal = session.scalars(
            select(StockBalance).where(StockBalance.location_id == loc.id, StockBalance.batch_id == batch.id)
        ).first()
        qty = bal.qty if bal else 0
        if qty == 0:
            raise LedgerError(f"No lot {batch.lot_number} left at {loc.name} to dispose of.")
    m = ledger.post(session, kind="dispose", batch_id=batch.id, qty=qty, actor=actor, from_location_id=loc.id, reason=why)
    item = batch.item
    audit(session, actor, "Disposed of stock", "batch", batch.id, location=loc.name, qty=qty, reason=why,
          value_rm=float(item.unit_cost * qty))
    return m
