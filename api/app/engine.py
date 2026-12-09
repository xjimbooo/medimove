"""Decision rules. Pure functions: no database, no clock, so tests can pin the story numbers."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

# How long a ward-to-ward run normally takes, and how late it can be before it counts as delayed.
EXPECTED_RUN_MINUTES = 5
DELAY_MARGIN_MINUTES = 7
# No scan or heartbeat for this long -> show "Last seen", never "lost".
LAST_SEEN_AFTER_MINUTES = 5


@dataclass
class Batch:
    id: str
    qty: float
    expires_at: datetime


@dataclass
class Location:
    id: str
    name: str
    kind: str  # "store" | "ward"
    usage_per_hour: float
    safe_min: float
    next_delivery_at: datetime
    counted_at: datetime
    batches: list[Batch] = field(default_factory=list)

    @property
    def stock(self) -> float:
        return sum(b.qty for b in self.batches)


def hours_between(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


def fmt_time(t: datetime) -> str:
    """11:00 PM style, without relying on platform-specific strftime flags."""
    hour = t.hour % 12 or 12
    return f"{hour}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def fmt_qty(q: float) -> str:
    return str(int(round(q)))


@dataclass
class Stockout:
    hours_left: float | None  # None = not using any
    runs_out_at: datetime | None
    hours_to_delivery: float
    shortfall: int  # sets missing before the next delivery


def stockout(stock: float, usage_per_hour: float, now: datetime, delivery_at: datetime) -> Stockout:
    to_delivery = max(0.0, hours_between(now, delivery_at))
    if usage_per_hour <= 0:
        return Stockout(None, None, to_delivery, 0)
    hours_left = stock / usage_per_hour
    runs_out_at = now + timedelta(hours=hours_left)
    need = usage_per_hour * to_delivery
    shortfall = max(0, math.ceil(need - stock - 1e-9))
    return Stockout(hours_left, runs_out_at, to_delivery, shortfall)


def expiry_spare(batches: list[Batch], usage_per_hour: float, now: datetime) -> dict[str, int]:
    """Sets in each batch that will expire before the ward can use them.

    Uses the earliest-expiring batch first, so usage counted against one batch
    isn't counted again against a later one.
    """
    spare: dict[str, int] = {}
    used_before = 0.0
    for b in sorted(batches, key=lambda b: b.expires_at):
        capacity = usage_per_hour * max(0.0, hours_between(now, b.expires_at)) - used_before
        use = min(max(capacity, 0.0), b.qty)
        spare[b.id] = max(0, math.floor(b.qty - use + 1e-9))
        used_before += use
    return spare


def max_safe_give(loc: Location, now: datetime) -> int:
    """Most a donor can give and still cover its own use to its next delivery, plus its safe minimum."""
    keep = loc.usage_per_hour * max(0.0, hours_between(now, loc.next_delivery_at)) + loc.safe_min
    return max(0, math.floor(loc.stock - keep + 1e-9))


def usable_before_expiry(receiver: Location, batch: Batch, qty: int, now: datetime) -> int:
    """How many of qty sets from batch the receiver would use before they expire (so none are wasted there)."""
    incoming = Batch("__incoming__", qty, batch.expires_at)
    wasted = expiry_spare([*receiver.batches, incoming], receiver.usage_per_hour, now)[incoming.id]
    return qty - wasted


@dataclass
class Recommendation:
    to_id: str
    from_id: str
    batch_id: str | None
    qty: int
    reasons: list[str]
    donor_check: str
    explanation: str
    expiry_rescue: int  # sets in qty that would otherwise expire unused


def recommend(receiver: Location, locations: list[Location], now: datetime) -> Recommendation | None:
    """Pick who should give stock to a ward that will run short. None if it won't run short."""
    so = stockout(receiver.stock, receiver.usage_per_hour, now, receiver.next_delivery_at)
    if so.shortfall <= 0:
        return None

    shortage_line = (
        f"{receiver.name} may run out at {fmt_time(so.runs_out_at)}, before the "
        f"{fmt_time(receiver.next_delivery_at)} delivery. Usage is {fmt_qty(receiver.usage_per_hour)} sets an hour, "
        f"with {fmt_qty(receiver.stock)} left. Last counted {fmt_time(receiver.counted_at)}."
    )

    # Rank donor wards: those with stock about to expire first (two problems, one move), then the rest.
    options: list[tuple[int, int, Location, Batch | None, int]] = []
    for loc in locations:
        if loc.kind != "ward" or loc.id == receiver.id:
            continue
        safe = max_safe_give(loc, now)
        if safe <= 0:
            continue
        spare = expiry_spare(loc.batches, loc.usage_per_hour, now)
        # One transfer moves one batch. Try batches that would expire unused first, then the rest,
        # earliest expiry first, and take the first that can cover the shortfall.
        ordered = sorted(loc.batches, key=lambda b: (spare.get(b.id, 0) == 0, b.expires_at))
        for batch in ordered:
            rescue = spare.get(batch.id, 0)
            qty = min(max(so.shortfall, rescue), safe, math.floor(batch.qty))
            qty = min(qty, usable_before_expiry(receiver, batch, qty, now))
            if qty >= so.shortfall:
                options.append((min(rescue, qty), safe, loc, batch, qty))
                break

    if options:
        options.sort(key=lambda o: (o[0], o[1]), reverse=True)
        rescue, safe, donor, batch, qty = options[0]
        rescued = min(rescue, qty)
        left = donor.stock - qty
        donor_check = (
            f"{donor.name} keeps {fmt_qty(left)} sets, enough for its own use until "
            f"{fmt_time(donor.next_delivery_at)} plus its safe minimum of {fmt_qty(donor.safe_min)}."
        )
        reasons = [
            f"{receiver.name} is {so.shortfall} sets short before its {fmt_time(receiver.next_delivery_at)} delivery.",
        ]
        if rescued:
            reasons.append(
                f"{donor.name} has {rescued} sets that will expire before it can use them "
                f"(it uses {fmt_qty(donor.usage_per_hour * 24)} a day)."
            )
        tail = (
            f"Move {qty} sets from {donor.name}, which would otherwise expire unused."
            if rescued >= qty
            else f"Move {qty} sets from {donor.name}."
        )
        return Recommendation(
            to_id=receiver.id,
            from_id=donor.id,
            batch_id=batch.id if batch else None,
            qty=qty,
            reasons=reasons,
            donor_check=donor_check,
            explanation=f"{shortage_line} {tail}",
            expiry_rescue=rescued,
        )

    # No ward can give enough without going short itself: say no, and use the central store.
    store = next((l for l in locations if l.kind == "store"), None)
    if store is None:
        return None
    batch = min(store.batches, key=lambda b: b.expires_at) if store.batches else None
    donor_check = "No ward can spare enough without running short itself."
    return Recommendation(
        to_id=receiver.id,
        from_id=store.id,
        batch_id=batch.id if batch else None,
        qty=so.shortfall,
        reasons=[f"{receiver.name} is {so.shortfall} sets short before its delivery."],
        donor_check=donor_check,
        explanation=f"{shortage_line} No ward can safely spare stock, so send {so.shortfall} sets from {store.name}.",
        expiry_rescue=0,
    )


@dataclass
class TransferState:
    state: str  # awaiting_approval | approved | rejected | in_transit | delayed | last_seen | confirmed
    label: str
    detail: str
    delayed: bool


def transfer_state(
    status: str,
    now: datetime,
    scanned_out_at: datetime | None,
    scanned_in_at: datetime | None,
    last_seen_at: datetime | None,
    last_seen_zone: str | None,
    expected_minutes: float = EXPECTED_RUN_MINUTES,
) -> TransferState:
    if status == "proposed":
        return TransferState("awaiting_approval", "Awaiting approval", "Supervisor to approve or reject.", False)
    if status == "rejected":
        return TransferState("rejected", "Rejected", "Not moved.", False)
    if status == "approved":
        return TransferState("approved", "Approved", "Waiting for the runner to scan out.", False)
    if status == "delivered":
        when = fmt_time(scanned_in_at) if scanned_in_at else ""
        return TransferState("confirmed", "Confirmed", f"Scanned in at {when}.", False)

    # In transit: never "lost". Late -> delayed. Quiet -> last seen with zone and time.
    out = scanned_out_at or now
    elapsed = (now - out).total_seconds() / 60
    delayed = elapsed > expected_minutes + DELAY_MARGIN_MINUTES
    last = max(t for t in (scanned_out_at, last_seen_at) if t is not None) if (scanned_out_at or last_seen_at) else now
    quiet = (now - last).total_seconds() / 60
    zone = last_seen_zone or "scan-out point"
    if quiet > LAST_SEEN_AFTER_MINUTES:
        extra = f" Expected {round(expected_minutes)} min, now {round(elapsed)} min." if delayed else ""
        return TransferState("last_seen", "Last seen", f"{zone}, {fmt_time(last)}. Not marked missing.{extra}", delayed)
    if delayed:
        return TransferState(
            "delayed", "Delayed", f"Expected {round(expected_minutes)} min, now {round(elapsed)} min. Prompt the runner.", True
        )
    return TransferState("in_transit", "In transit", f"Scanned out {fmt_time(out)}. Last at {zone}.", False)
