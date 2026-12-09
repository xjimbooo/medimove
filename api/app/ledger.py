"""The stock ledger: the only code that changes stock.

post() writes one movement and updates the balances it touches in the same transaction, so the
ledger and the balances always agree. It refuses moves that would take a location below zero.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import clock
from app.models import Batch, Location, Movement, StockBalance


@dataclass(frozen=True)
class Actor:
    role: str
    name: str


SYSTEM = Actor("system", "MediMove")


class LedgerError(ValueError):
    """A movement that breaks a stock rule (shown to the user as a 409 with this message)."""


# Which side(s) each kind of movement must have: (needs from_location, needs to_location).
# None = optional. adjust and count need exactly one side (stock found, or stock missing).
SIDES: dict[str, tuple[bool | None, bool | None]] = {
    "opening": (False, True),
    "receive": (False, True),
    "issue": (True, True),
    "transfer": (True, True),
    "use": (True, False),
    "dispose": (True, False),
    "return": (True, None),  # to the store, or back to the supplier (no to_location)
    "adjust": (None, None),
    "count": (None, None),
}


def _check_sides(kind: str, from_id: int | None, to_id: int | None) -> None:
    if kind not in SIDES:
        raise LedgerError(f"Unknown movement kind: {kind}")
    need_from, need_to = SIDES[kind]
    if kind in ("adjust", "count"):
        if (from_id is None) == (to_id is None):
            raise LedgerError(f"A {kind} takes stock out of one location or adds it to one, not both.")
        return
    if need_from is True and from_id is None:
        raise LedgerError(f"A {kind} needs a location the stock comes from.")
    if need_from is False and from_id is not None:
        raise LedgerError(f"A {kind} can't take stock from a location.")
    if need_to is True and to_id is None:
        raise LedgerError(f"A {kind} needs a location the stock goes to.")
    if need_to is False and to_id is not None:
        raise LedgerError(f"A {kind} can't put stock into a location.")
    if from_id is not None and from_id == to_id:
        raise LedgerError("Stock can't move to the same location it comes from.")


def post(
    session: Session,
    *,
    kind: str,
    batch_id: int,
    qty: int,
    actor: Actor,
    from_location_id: int | None = None,
    to_location_id: int | None = None,
    reason: str | None = None,
    reference: str | None = None,
    occurred_at: datetime | None = None,
) -> Movement:
    """Record one movement and update balances. The caller commits (or rolls back) the session."""
    if qty <= 0:
        raise LedgerError("Quantity must be more than zero.")
    _check_sides(kind, from_location_id, to_location_id)
    batch = session.get(Batch, batch_id)
    if batch is None:
        raise LedgerError(f"Batch {batch_id} not found.")
    now = clock.now()

    if from_location_id is not None:
        balance = session.scalars(
            select(StockBalance)
            .where(StockBalance.location_id == from_location_id, StockBalance.batch_id == batch_id)
            .with_for_update()
        ).first()
        have = balance.qty if balance else 0
        if have < qty:
            where = session.get(Location, from_location_id)
            raise LedgerError(
                f"Only {have} of {batch.item.name} (lot {batch.lot_number}) at {where.name if where else 'that location'}; "
                f"can't take {qty}."
            )
        balance.qty -= qty
        balance.updated_at = now

    if to_location_id is not None:
        session.execute(
            insert(StockBalance)
            .values(location_id=to_location_id, item_id=batch.item_id, batch_id=batch_id, qty=qty, updated_at=now)
            .on_conflict_do_update(
                index_elements=["location_id", "batch_id"],
                set_={"qty": StockBalance.qty + qty, "updated_at": now},
            )
        )

    movement = Movement(
        kind=kind,
        item_id=batch.item_id,
        batch_id=batch_id,
        qty=qty,
        from_location_id=from_location_id,
        to_location_id=to_location_id,
        reason=reason,
        reference=reference,
        actor_role=actor.role,
        actor_name=actor.name,
        occurred_at=occurred_at or now,
    )
    session.add(movement)
    session.flush()
    return movement


def fefo_batches(session: Session, location_id: int, item_id: int) -> list[StockBalance]:
    """Balances of an item at a location, earliest expiry first (the order to pick and use them)."""
    return list(
        session.scalars(
            select(StockBalance)
            .join(Batch, StockBalance.batch_id == Batch.id)
            .where(StockBalance.location_id == location_id, StockBalance.item_id == item_id, StockBalance.qty > 0)
            .order_by(Batch.expires_on, Batch.id)
        )
    )
