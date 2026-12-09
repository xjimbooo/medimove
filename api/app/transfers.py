"""Transfers: request -> approve -> scan out -> (in transit) -> scan in.

Stock is never "somewhere on the way" off the books: scanning out moves it from the source into the
In transit location; scanning in moves it on to the destination. Phone scans carry the phone's own
time and a client id, so a scan replayed from the offline queue is counted once, at the time it
really happened. A run that goes quiet shows "last seen" with its last place, never "lost".
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock, ledger
from app.ledger import Actor, LedgerError
from app.models import (
    TRANSIT_CODE,
    Batch,
    Item,
    Location,
    Movement,
    StockBalance,
    Transfer,
    TransferEvent,
)
from app.operations import _pick, _usable, audit

EXPECTED_MINUTES = 10  # a normal run inside the hospital
DELAY_MARGIN_MINUTES = 5  # late beyond expected + this = delayed
QUIET_MINUTES = 5  # no scan or heartbeat for this long = "last seen"
OPEN = ("proposed", "requested", "approved", "in_transit")


class NotAllowed(Exception):
    """The acting role may not do this to this transfer (403)."""


def who(actor: Actor) -> str:
    return f"{actor.name} ({actor.role})"


def transit(session: Session) -> Location:
    return session.scalars(select(Location).where(Location.code == TRANSIT_CODE)).one()


def get(session: Session, transfer_id: int) -> Transfer:
    t = session.get(Transfer, transfer_id)
    if t is None:
        raise LookupError(f"Transfer {transfer_id} not found")
    return t


def _event(session: Session, t: Transfer, actor: Actor, kind: str, *, occurred_at: datetime | None = None,
           zone: str | None = None, note: str | None = None, client_event_id: str | None = None) -> TransferEvent:
    e = TransferEvent(
        transfer_id=t.id, kind=kind, zone=zone, note=note, actor=who(actor),
        occurred_at=occurred_at or clock.now(), recorded_at=clock.now(), client_event_id=client_event_id,
    )
    session.add(e)
    return e


# ---------------------------------------------------------------- requests and decisions


def create(
    session: Session, actor: Actor, *, from_location_id: int, to_location_id: int, item_id: int, qty: int,
    reason: str | None = None, kind: str = "request",
) -> Transfer:
    src = session.get(Location, from_location_id)
    dst = session.get(Location, to_location_id)
    item = session.get(Item, item_id)
    if src is None or dst is None or item is None:
        raise LedgerError("Choose where from, where to, and the item.")
    if "transit" in (src.kind, dst.kind):
        raise LedgerError("Choose real places, not In transit.")
    if src.id == dst.id:
        raise LedgerError("From and to are the same place.")
    if qty <= 0:
        raise LedgerError("Quantity must be more than zero.")
    have = sum(b.qty for b in _usable(session, src.id, item.id))
    if have < qty:
        raise LedgerError(f"{src.name} has only {have} usable {item.name}; can't send {qty}.")
    now = clock.now()
    t = Transfer(
        kind=kind, status="proposed" if kind == "rescue" else "requested", item_id=item.id, qty=qty,
        from_location_id=src.id, to_location_id=dst.id, reason=(reason or "").strip() or None,
        requested_by=who(actor), requested_at=now, expected_minutes=EXPECTED_MINUTES,
    )
    session.add(t)
    session.flush()
    _event(session, t, actor, t.status, note=t.reason)
    audit(session, actor, "Transfer requested", "transfer", t.id, number=t.number, qty=qty, item=item.name,
          route=f"{src.name} -> {dst.name}")
    return t


def may_decide(actor: Actor, t: Transfer) -> bool:
    """Store stock: storekeeper or supervisor. Ward stock (taking from another ward): supervisor only."""
    if actor.role in ("supervisor", "admin"):
        return True
    return actor.role == "storekeeper" and t.from_location.kind == "store"


def _decide(session: Session, actor: Actor, t: Transfer, status: str, note: str | None) -> None:
    if t.status not in ("requested", "proposed"):
        raise LedgerError(f"{t.number} is {t.status.replace('_', ' ')}, not waiting for a decision.")
    if not may_decide(actor, t):
        raise NotAllowed("Only a supervisor can approve taking stock from another ward.")
    t.status = status
    t.decided_by = who(actor)
    t.decided_at = clock.now()
    t.decision_note = (note or "").strip() or None
    _event(session, t, actor, status, note=t.decision_note)
    audit(session, actor, f"Transfer {status}", "transfer", t.id, number=t.number, note=t.decision_note)


def approve(session: Session, actor: Actor, transfer_id: int, note: str | None = None) -> Transfer:
    t = get(session, transfer_id)
    _decide(session, actor, t, "approved", note)
    return t


def reject(session: Session, actor: Actor, transfer_id: int, note: str | None) -> Transfer:
    t = get(session, transfer_id)
    if not (note or "").strip():
        raise LedgerError("Say why it is rejected, so the requester knows what to do instead.")
    _decide(session, actor, t, "rejected", note)
    return t


def cancel(session: Session, actor: Actor, transfer_id: int, note: str | None = None) -> Transfer:
    t = get(session, transfer_id)
    if t.status not in ("requested", "proposed", "approved"):
        raise LedgerError(f"{t.number} is {t.status.replace('_', ' ')}; only transfers that haven't left can be cancelled.")
    if actor.role not in ("supervisor", "admin") and t.requested_by != who(actor):
        raise NotAllowed("Only the person who asked, or a supervisor, can cancel it.")
    t.status = "cancelled"
    _event(session, t, actor, "cancelled", note=note)
    audit(session, actor, "Transfer cancelled", "transfer", t.id, number=t.number, note=note)
    return t


def accept(session: Session, actor: Actor, transfer_id: int) -> Transfer:
    """A runner takes the task."""
    t = get(session, transfer_id)
    if t.status != "approved":
        raise LedgerError(f"{t.number} is {t.status.replace('_', ' ')}; runners take approved tasks.")
    if t.runner and t.runner != actor.name:
        raise LedgerError(f"{t.number} is already taken by {t.runner}.")
    t.runner = actor.name
    _event(session, t, actor, "accepted")
    return t


# ---------------------------------------------------------------- scans from the phone


def _parse(code: str | None) -> tuple[str, str] | None:
    """('batch', '123') or ('location', 'WARD-B') from a QR label (see web/src/lib/qr.ts)."""
    if not code:
        return None
    text = code.strip()
    if text.startswith("MM:B:") and text[5:].isdigit():
        return ("batch", text[5:])
    if text.startswith("MM:L:") and text[5:]:
        return ("location", text[5:])
    raise LedgerError(f"Not a MediMove label: {text[:40]}")


def record_event(
    session: Session, actor: Actor, transfer_id: int, *, kind: str, client_event_id: str | None = None,
    code: str | None = None, zone: str | None = None, occurred_at: datetime | None = None,
) -> tuple[TransferEvent, bool]:
    """A scan or location update from a phone. Returns (event, already_recorded)."""
    if client_event_id:
        seen = session.scalars(select(TransferEvent).where(TransferEvent.client_event_id == client_event_id)).first()
        if seen is not None:
            return seen, True  # replayed from the offline queue: already counted

    now = clock.now()
    when = occurred_at or now
    if when.tzinfo is None:
        when = when.replace(tzinfo=clock.MYT)
    when = min(when, now)  # a phone clock running fast can't put a scan in the future
    t = get(session, transfer_id)
    label = _parse(code)
    # Nor can a slow one put it before the step it follows (approval, then scan out).
    earliest = t.scanned_out_at if kind in ("scan_in", "heartbeat") else t.decided_at
    if earliest is not None:
        when = max(when, earliest)

    if kind == "scan_out":
        event = _scan_out(session, actor, t, label, when)
    elif kind == "scan_in":
        event = _scan_in(session, actor, t, label, when)
    elif kind == "heartbeat":
        if t.status != "in_transit":
            raise LedgerError(f"{t.number} is not on the way.")
        place = zone or (_location_name(session, label) if label else None) or "On the move"
        if t.last_seen_at is None or when >= t.last_seen_at:
            t.last_seen_at, t.last_seen_zone = when, place
        event = _event(session, t, actor, "heartbeat", occurred_at=when, zone=place)
    else:
        raise LedgerError(f"Unknown scan kind: {kind}")
    event.client_event_id = client_event_id
    session.flush()
    return event, False


def _location_name(session: Session, label: tuple[str, str]) -> str | None:
    if label[0] != "location":
        return None
    loc = session.scalars(select(Location).where(Location.code == label[1])).first()
    return loc.name if loc else None


def _movement_kind(t: Transfer) -> str:
    return "issue" if t.from_location.kind == "store" else "transfer"


def _scan_out(session: Session, actor: Actor, t: Transfer, label, when: datetime) -> TransferEvent:
    if t.status != "approved":
        raise LedgerError(f"{t.number} is {t.status.replace('_', ' ')}; it can be picked up once approved.")
    src, item = t.from_location, t.item
    picks: list[tuple[Batch, int]]
    if label and label[0] == "location":
        if label[1] != src.code:
            raise LedgerError(f"This label is {_location_name(session, label) or label[1]}. Pick up at {src.name}.")
        picks = _pick(session, src, item, t.qty)
    elif label and label[0] == "batch":
        batch = session.get(Batch, int(label[1]))
        if batch is None or batch.item_id != item.id:
            raise LedgerError(f"That box is not {item.name}.")
        if batch.expires_on < clock.today():
            raise LedgerError(f"That box (lot {batch.lot_number}) has expired. Take another one.")
        bal = session.scalars(
            select(StockBalance).where(StockBalance.location_id == src.id, StockBalance.batch_id == batch.id)
        ).first()
        here = bal.qty if bal else 0
        if here == 0:
            raise LedgerError(f"Lot {batch.lot_number} is not at {src.name}.")
        # The scanned box first, then earliest expiry for the rest.
        take = min(here, t.qty)
        picks = [(batch, take)]
        if take < t.qty:
            rest = [(b, q) for b, q in _pick(session, src, item, t.qty) if b.id != batch.id]
            left = t.qty - take
            for b, q in rest:
                if left == 0:
                    break
                picks.append((b, min(q, left)))
                left -= min(q, left)
            if left > 0:
                raise LedgerError(f"Only {t.qty - left} usable {item.name} at {src.name}; the task needs {t.qty}.")
    else:
        picks = _pick(session, src, item, t.qty)

    hold = transit(session)
    for batch, q in picks:
        ledger.post(session, kind=_movement_kind(t), batch_id=batch.id, qty=q, actor=actor,
                    from_location_id=src.id, to_location_id=hold.id, reference=t.number,
                    reason=f"Picked up for {t.to_location.name}", occurred_at=when)
    t.status = "in_transit"
    t.runner = t.runner or actor.name
    t.scanned_out_at = when
    t.last_seen_at, t.last_seen_zone = when, src.name
    return _event(session, t, actor, "scan_out", occurred_at=when, zone=src.name)


def _scan_in(session: Session, actor: Actor, t: Transfer, label, when: datetime) -> TransferEvent:
    if t.status != "in_transit":
        raise LedgerError(f"{t.number} is {t.status.replace('_', ' ')}; scan it out first.")
    dst = t.to_location
    if label and label[0] == "location" and label[1] != dst.code:
        raise LedgerError(f"This label is {_location_name(session, label) or label[1]}. The task goes to {dst.name}.")
    hold = transit(session)
    # Whatever this transfer put into transit goes on to the destination, batch by batch.
    out = session.execute(
        select(Movement.batch_id, Movement.qty).where(Movement.reference == t.number, Movement.to_location_id == hold.id)
    ).all()
    for batch_id, q in out:
        ledger.post(session, kind=_movement_kind(t), batch_id=batch_id, qty=q, actor=actor,
                    from_location_id=hold.id, to_location_id=dst.id, reference=t.number,
                    reason=f"Delivered from {t.from_location.name}", occurred_at=when)
    t.status = "received"
    t.received_at = when
    t.last_seen_at, t.last_seen_zone = when, dst.name
    audit(session, actor, "Transfer received", "transfer", t.id, number=t.number, at=dst.name)
    return _event(session, t, actor, "scan_in", occurred_at=when, zone=dst.name)


# ---------------------------------------------------------------- reading


def state(t: Transfer, now: datetime | None = None) -> tuple[str, str]:
    """(state, detail) for screens. In transit becomes delayed or last seen; never lost."""
    now = now or clock.now()
    if t.status != "in_transit":
        return t.status, {
            "proposed": "Suggested by MediMove. Waiting for a decision.",
            "requested": "Waiting for approval.",
            "approved": f"Approved. {('Taken by ' + t.runner) if t.runner else 'Waiting for a runner.'}",
            "received": f"Received at {t.to_location.name}.",
            "rejected": f"Rejected: {t.decision_note}" if t.decision_note else "Rejected.",
            "cancelled": "Cancelled.",
        }[t.status]
    elapsed = (now - t.scanned_out_at).total_seconds() / 60
    quiet = (now - (t.last_seen_at or t.scanned_out_at)).total_seconds() / 60
    late = elapsed > t.expected_minutes + DELAY_MARGIN_MINUTES
    if quiet >= QUIET_MINUTES:
        extra = f" Expected {t.expected_minutes} min, now {round(elapsed)}." if late else ""
        return "last_seen", f"Last seen at {t.last_seen_zone}, {round(quiet)} min ago. Not marked missing.{extra}"
    if late:
        return "delayed", f"Expected {t.expected_minutes} min, now {round(elapsed)} min. Check with {t.runner}."
    return "in_transit", f"With {t.runner}, last at {t.last_seen_zone}."


def to_dict(t: Transfer, with_events: bool = False) -> dict[str, Any]:
    st, detail = state(t)
    out = {
        "id": t.id,
        "number": t.number,
        "kind": t.kind,
        "status": t.status,
        "state": st,
        "state_detail": detail,
        "item_id": t.item_id,
        "sku": t.item.sku,
        "item_name": t.item.name,
        "unit": t.item.unit,
        "qty": t.qty,
        "from_id": t.from_location_id,
        "from_code": t.from_location.code,
        "from_name": t.from_location.name,
        "to_id": t.to_location_id,
        "to_code": t.to_location.code,
        "to_name": t.to_location.name,
        "reason": t.reason,
        "requested_by": t.requested_by,
        "requested_at": t.requested_at.isoformat(),
        "decided_by": t.decided_by,
        "decided_at": t.decided_at.isoformat() if t.decided_at else None,
        "decision_note": t.decision_note,
        "runner": t.runner,
        "expected_minutes": t.expected_minutes,
        "scanned_out_at": t.scanned_out_at.isoformat() if t.scanned_out_at else None,
        "received_at": t.received_at.isoformat() if t.received_at else None,
        "last_seen_zone": t.last_seen_zone,
        "last_seen_at": t.last_seen_at.isoformat() if t.last_seen_at else None,
        "details": t.details,
        "expiry_rescue": t.expiry_rescue or 0,
    }
    if with_events:
        out["events"] = [
            {
                "id": e.id, "kind": e.kind, "zone": e.zone, "note": e.note, "actor": e.actor,
                "occurred_at": e.occurred_at.isoformat(), "recorded_at": e.recorded_at.isoformat(),
                # Recorded well after it happened: it waited in a phone's offline queue.
                "synced_late": (e.recorded_at - e.occurred_at) > timedelta(seconds=30),
            }
            for e in t.events
        ]
    return out


def open_and_recent(session: Session, limit: int = 50) -> list[Transfer]:
    open_ = list(session.scalars(select(Transfer).where(Transfer.status.in_(OPEN)).order_by(Transfer.id.desc())))
    done = list(
        session.scalars(
            select(Transfer).where(Transfer.status.not_in(OPEN)).order_by(Transfer.id.desc()).limit(limit)
        )
    )
    return open_ + done
