"""Demo tools for the 3-minute story. Everything goes through the real ledger and rules.

- restart: fresh demo data, clock at the next 11 PM (the night shift)
- spike: Ward B used 30 IV sets in the last 3 hours (Nurse Aina's busy evening)
- busy: a ward suddenly uses a lot, so it can't give stock away
- advance: move the clock on
- runner steps and a delay, for a demo on one screen without a phone
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app import clock, ledger, seed, transfers as tr
from app.insights import mode, set_mode
from app.ledger import Actor, LedgerError
from app.models import Item, Location, Setting, Transfer

STORY_HOUR = 23
NURSE = Actor("nurse", "Aina (Ward B)")
RUNNER = Actor("runner", "Ravi")


def _save_offset(session: Session) -> None:
    s = session.get(Setting, "demo_clock")
    value = {"offset_seconds": clock.offset().total_seconds()}
    if s is None:
        session.add(Setting(key="demo_clock", value=value))
    else:
        s.value = value


def load(session: Session) -> None:
    """At startup: put the clock back where the demo left it."""
    s = session.get(Setting, "demo_clock")
    clock.load_offset(timedelta(seconds=(s.value or {}).get("offset_seconds", 0)) if s else timedelta(0))


def story_id(session: Session) -> str:
    """Changes on every restart, so screens with their own simulation (the dripometer) start over."""
    s = session.get(Setting, "demo_story")
    return str((s.value or {}).get("id", "initial")) if s else "initial"


def state(session: Session) -> dict[str, Any]:
    return {
        "story_id": story_id(session),
        "now": clock.now().isoformat(),
        "offset_minutes": round(clock.offset().total_seconds() / 60),
        "demo_time": clock.offset().total_seconds() > 0,
        "forecast_mode": mode(session),
    }


def restart(session: Session) -> None:
    """Fresh demo data with the clock at the next 11 PM."""
    keep_mode = mode(session)
    now = clock.now()
    target = now.replace(hour=STORY_HOUR, minute=0, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    clock.set_offset(clock.offset() + (target - now))
    seed.run(session)  # wipes every table, settings included
    set_mode(session, keep_mode)
    _save_offset(session)
    session.add(Setting(key="demo_story", value={"id": clock.real_now().strftime("%Y%m%d%H%M%S%f")}))
    session.commit()


def advance(session: Session, minutes: int) -> None:
    if not 1 <= minutes <= 24 * 60:
        raise LedgerError("Move the clock between 1 minute and a day.")
    clock.set_offset(clock.offset() + timedelta(minutes=minutes))
    _save_offset(session)


def _loc(session: Session, code: str) -> Location:
    loc = session.scalars(select(Location).where(Location.code == code)).first()
    if loc is None:
        raise LedgerError(f"No location {code}.")
    return loc


def _use_over(session: Session, location: Location, item: Item, qty: int, hours: int, actor: Actor) -> int:
    """Record qty used, spread over the last `hours` hours, earliest-expiring lot first."""
    from app.operations import _pick

    picks = _pick(session, location, item, qty)
    now = clock.now()
    chunks = max(1, hours * 2)  # one record every half hour
    size = -(-qty // chunks)  # ceiling division
    used, i = 0, 0
    for batch, q in picks:
        while q > 0:
            take = min(size, q)
            when = now - timedelta(minutes=hours * 60 * (1 - (min(i, chunks - 1) + 0.5) / chunks))
            ledger.post(session, kind="use", batch_id=batch.id, qty=take, actor=actor,
                        from_location_id=location.id, reason=f"Used at {location.name}", occurred_at=when)
            used, q, i = used + take, q - take, i + 1
    return used


def spike(session: Session) -> int:
    """Ward B's busy evening: 30 IV sets used in the last 3 hours (about 6x usual)."""
    ward = _loc(session, "WARD-B")
    iv = session.scalars(select(Item).where(Item.sku == "IV-001")).one()
    return _use_over(session, ward, iv, 30, 3, NURSE)


def busy(session: Session, code: str) -> int:
    """A ward suddenly needs its own IV sets (e.g. several new admissions), so it can't give any."""
    ward = _loc(session, code)
    iv = session.scalars(select(Item).where(Item.sku == "IV-001")).one()
    from app.operations import _usable

    have = sum(b.qty for b in _usable(session, ward.id, iv.id))
    qty = max(1, have - 25)
    return _use_over(session, ward, iv, qty, 3, Actor("nurse", f"Nurse ({ward.name})"))


def planned(session: Session, actor: Actor) -> Transfer:
    """A planned bulk move: 20 IV sets from Ward A to the theatre for tomorrow's list, approved.
    A transfer, not a use: the forecast doesn't count it as Ward A's demand."""
    src, dst = _loc(session, "WARD-A"), _loc(session, "OT")
    iv = session.scalars(select(Item).where(Item.sku == "IV-001")).one()
    t = tr.create(session, actor, from_location_id=src.id, to_location_id=dst.id, item_id=iv.id, qty=20,
                  reason="Planned: tomorrow's theatre list", kind="planned")
    tr.approve(session, actor, t.id, "Planned bulk transfer (demo)")
    return t


def runner_step(session: Session, transfer_id: int, step: str) -> Transfer:
    """Act as Ravi on one screen: take the task, scan out at the source, scan in at the destination."""
    t = tr.get(session, transfer_id)
    if step == "scan_out":
        if t.status == "approved" and not t.runner:
            tr.accept(session, RUNNER, t.id)
        tr.record_event(session, RUNNER, t.id, kind="scan_out", code=f"MM:L:{t.from_location.code}")
    elif step == "lift":
        tr.record_event(session, RUNNER, t.id, kind="heartbeat", zone="Lift, Level 3")
    elif step == "scan_in":
        tr.record_event(session, RUNNER, t.id, kind="scan_in", code=f"MM:L:{t.to_location.code}")
    else:
        raise LedgerError(f"Unknown runner step: {step}")
    return t


def delay(session: Session, transfer_id: int) -> Transfer:
    """The run takes too long while the phone still reports: 20 minutes later, still in the corridor."""
    t = tr.get(session, transfer_id)
    if t.status != "in_transit":
        raise LedgerError(f"{t.number} is not on the way. Scan it out first.")
    advance(session, 20)
    tr.record_event(session, RUNNER, t.id, kind="heartbeat", zone="Corridor, Level 2")
    return t


# ---------------------------------------------------------------- dripometer

DRIP_SET = "IV-001"


FLUID_CATEGORY = "IV fluids"


def drip_set_change(
    session: Session, actor: Actor, location_id: int, bed: str, key: str, story: str, fluid_sku: str | None = None,
) -> tuple[Any, bool]:
    """A nurse changes a patient's drip: one IV administration set, and one bag of the patient's fluid,
    used from the ward's stock through the ledger. Both or neither: if either is out of stock, nothing
    is taken. `key` makes it count once even if the screen sends it twice. `story` must be the current
    demo story: a screen still running the previous story's simulation can't take stock."""
    from app.models import Movement
    from app.operations import use

    if story != story_id(session):
        raise LedgerError("The demo story has restarted; this change belongs to the previous story.")
    key = f"DRIP:{key}"[:60]
    # Two screens (e.g. two open dashboards) send the same change at the same moment: take a lock on
    # the key for this transaction, so the second one waits and then finds the first one's record.
    session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": key})
    done = session.scalars(select(Movement).where(Movement.reference == key)).first()
    if done is not None:
        return done, False

    skus = [DRIP_SET] + ([fluid_sku] if fluid_sku else [])
    items = {i.sku: i for i in session.scalars(select(Item).where(Item.sku.in_(skus)))}
    if fluid_sku and (fluid_sku not in items or items[fluid_sku].category != FLUID_CATEGORY):
        raise LedgerError(f"{fluid_sku} is not an IV fluid in the catalogue.")
    moves = []
    for sku in skus:
        for m in use(session, actor, location_id, items[sku].id, 1):
            m.reference = key
            m.reason = f"Drip changed, bed {bed}" + (" (new bag and set)" if fluid_sku else " (new set)")
            moves.append(m)
    return moves[0], True
