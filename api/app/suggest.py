"""MediMove's suggestions: move stock to a ward that will run short, and tell people (simulated SMS).

For a ward that will run out before the next top-up, with nothing already on its way:
1. Other wards are donors only if they can give and still cover their own use until the top-up,
   their minimum, and anything they already promised. Each one ruled out gets a reason.
2. Donors whose stock would otherwise expire come first (two problems, one move). The lot moved must
   be one the receiving ward can use before it expires.
3. If no ward can spare enough, the central store.
The suggestion is a transfer in "proposed" state: a supervisor approves or rejects it.
Suggestions that no longer hold (shortage gone, donor now needs its stock) are withdrawn with a reason.
"""

from __future__ import annotations

import math
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import clock, insights
from app.insights import Outlook
from app.ledger import Actor, LedgerError
from app.models import Location, Notification, Transfer

MEDIMOVE = Actor("system", "MediMove")
OPEN = ("proposed", "requested", "approved", "in_transit")

# Simulated contacts (made-up numbers).
CONTACTS = {
    "supervisor": ("Night supervisor", "+60 12-000 0001"),
    "runner": ("Ravi", "+60 12-000 0002"),
    "storekeeper": ("Siti", "+60 12-000 0003"),
}


def hhmm(t) -> str:
    return t.strftime("%I:%M %p").lstrip("0")


def sms(session: Session, key: str, role: str, body: str) -> None:
    """Simulated SMS, once per key."""
    if session.scalars(select(Notification).where(Notification.key == key)).first():
        return
    name, number = CONTACTS[role]
    session.add(Notification(key=key, to_role=role, to_name=name, to_number=number, body=body, sent_at=clock.now()))


def _promised(session: Session) -> dict[tuple[int, int], int]:
    rows = session.execute(
        select(Transfer.from_location_id, Transfer.item_id, func.sum(Transfer.qty))
        .where(Transfer.status.in_(("proposed", "requested", "approved")))
        .group_by(Transfer.from_location_id, Transfer.item_id)
    )
    return {(loc, item): int(q) for loc, item, q in rows}


def _usable_by(receiver: Outlook, expires_on, qty: int) -> int:
    """How much of qty the receiver would use before that expiry date (its own earlier lots go first)."""
    days = (expires_on - clock.today()).days
    earlier = sum(q for b, q in receiver.row.batches if b.expires_on <= expires_on and b.expires_on >= clock.today())
    return max(0, min(qty, math.floor(receiver.daily_rate * days - earlier)))


def recommend(session: Session, receiver: Outlook, all_: list[Outlook], promised: dict) -> dict[str, Any] | None:
    item, ward = receiver.row.item, receiver.row.location
    short = receiver.shortfall
    if short <= 0:
        return None
    options, ruled_out = [], []
    for d in all_:
        if d.row.item.id != item.id or d.row.location.id == ward.id:
            continue
        keep = d.need + d.row.par.min_qty + promised.get((d.row.location.id, item.id), 0)
        safe = math.floor(d.stock - keep)
        if safe < short:
            ruled_out.append(
                f"{d.row.location.name} can't give {short}: it needs about {math.ceil(keep)} of its {d.stock} "
                f"for its own use until the top-up, its minimum and transfers already promised."
            )
            continue
        # Lots that would expire unused first, then earliest expiry; one lot per transfer.
        lots = sorted(((b, q) for b, q in d.row.batches if b.expires_on >= clock.today()),
                      key=lambda x: (d.spare.get(x[0].id, 0) == 0, x[0].expires_on))
        for b, q in lots:
            rescue = d.spare.get(b.id, 0)
            qty = min(max(short, rescue), safe, q)
            qty = min(qty, _usable_by(receiver, b.expires_on, qty))
            if qty >= short:
                options.append((min(rescue, qty), safe, d, b, qty))
                break
        else:
            ruled_out.append(f"{d.row.location.name} has no single lot {ward.name} could use before it expires.")

    rate = (f"{receiver.rate_per_hour:.1f} an hour" if receiver.rate_per_hour >= 0.5
            else f"{receiver.rate_per_hour * 24:.0f} a day")
    when = (f"has run out of {item.name}" if receiver.stock == 0
            else f"may run out of {item.name} at {hhmm(receiver.runs_out_at)}, before the {insights.TOPUP_HOUR}:00 AM top-up")
    reason_short = (
        f"{ward.name} {when}. It has {receiver.stock} left and is using about {rate}"
        + (f" ({receiver.surge:.1f}× usual)" if receiver.surge and receiver.surge > 1.2 else "")
        + f" ({'AI forecast' if receiver.method == 'ai' else 'simple rule'})."
    )
    if options:
        options.sort(key=lambda o: (o[0], o[1]), reverse=True)
        rescue, safe, donor, batch, qty = options[0]
        donor_check = (f"{donor.row.location.name} keeps {donor.stock - qty}, enough for its own use until the top-up "
                       f"plus its minimum of {donor.row.par.min_qty}.")
        reasons = [f"{ward.name} is {short} short before the top-up."]
        if rescue:
            reasons.append(f"{rescue} of {donor.row.location.name}'s lot {batch.lot_number} would expire on "
                           f"{batch.expires_on:%d %b} before it can use them.")
        tail = (f"Move {qty} from {donor.row.location.name}, which would otherwise expire unused."
                if rescue >= qty else f"Move {qty} from {donor.row.location.name}.")
        return {"from": donor.row.location.id, "qty": qty, "rescue": rescue, "lot": batch.lot_number,
                "explanation": f"{reason_short} {tail}", "reasons": reasons, "donor_check": donor_check,
                "ruled_out": ruled_out}

    store = session.scalars(select(Location).where(Location.kind == "store")).first()
    return {"from": store.id, "qty": short, "rescue": 0, "lot": None,
            "explanation": f"{reason_short} No ward can safely spare it, so send {short} from {store.name}.",
            "reasons": [f"{ward.name} is {short} short before the top-up."],
            "donor_check": "No ward can spare enough without running short itself.", "ruled_out": ruled_out}


def _create(session: Session, receiver: Outlook, rec: dict[str, Any]) -> Transfer | None:
    from app import transfers as tr

    try:
        t = tr.create(session, MEDIMOVE, from_location_id=rec["from"], to_location_id=receiver.row.location.id,
                      item_id=receiver.row.item.id, qty=rec["qty"], reason=rec["explanation"], kind="rescue")
    except LedgerError:
        return None  # e.g. the store itself is short; the reorder alert covers it
    t.details = {k: rec[k] for k in ("reasons", "donor_check", "ruled_out", "lot")} | {"method": receiver.method}
    t.expiry_rescue = rec["rescue"]
    sms(session, f"proposed:{t.id}", "supervisor",
        f"MediMove: {rec['explanation']} Approve or reject {t.number} on the dashboard.")
    return t


def analyse(session: Session) -> None:
    """Re-check suggestions, make new ones, and send the SMS the current state calls for."""
    from app import transfers as tr

    outs = insights.outlooks(session)
    by_key = {(o.row.location.id, o.row.item.id): o for o in outs}

    # 1. Withdraw suggestions that no longer hold.
    for t in session.scalars(select(Transfer).where(Transfer.status == "proposed", Transfer.kind == "rescue")).all():
        o = by_key.get((t.to_location_id, t.item_id))
        if o is None or o.shortfall <= 0:
            t.status, t.decision_note = "cancelled", "Withdrawn by MediMove: no longer short before the top-up."
            continue
        promised = _promised(session)
        promised[(t.from_location_id, t.item_id)] = promised.get((t.from_location_id, t.item_id), 0) - t.qty
        rec = recommend(session, o, outs, promised)
        if rec and rec["from"] != t.from_location_id:
            why = next((r for r in rec["ruled_out"] if r.startswith(t.from_location.name)), "A better donor is available.")
            t.status, t.decision_note = "cancelled", f"Withdrawn by MediMove: {why}"

    # 2. New suggestions for wards that will run short with nothing on the way.
    open_to = {(loc, item) for loc, item in session.execute(
        select(Transfer.to_location_id, Transfer.item_id).where(Transfer.status.in_(OPEN)))}
    for o in sorted(outs, key=lambda o: -o.shortfall):
        key = (o.row.location.id, o.row.item.id)
        if o.shortfall <= 0 or key in open_to:
            continue
        rec = recommend(session, o, outs, _promised(session))
        if rec and _create(session, o, rec):
            open_to.add(key)

    # 3. SMS: approved tasks to the runner; late runs that still report to runner and supervisor.
    for t in session.scalars(select(Transfer).where(Transfer.status == "approved")):
        sms(session, f"task:{t.id}", "runner",
            f"MediMove task {t.number}: take {t.qty} {t.item.name} from {t.from_location.name} to {t.to_location.name}.")
    for t in session.scalars(select(Transfer).where(Transfer.status == "in_transit")):
        state, detail = tr.state(t)
        if state == "delayed":
            sms(session, f"delay:{t.id}:runner", "runner", f"MediMove: {t.number} is running late. {detail}")
            sms(session, f"delay:{t.id}:supervisor", "supervisor",
                f"MediMove: {t.number} to {t.to_location.name} is delayed. {detail}")
    session.flush()


def notifications(session: Session, limit: int = 50) -> list[dict[str, Any]]:
    return [
        {"id": n.id, "to_role": n.to_role, "to_name": n.to_name, "to_number": n.to_number, "body": n.body,
         "sent_at": n.sent_at.isoformat()}
        for n in session.scalars(select(Notification).order_by(Notification.id.desc()).limit(limit))
    ]
