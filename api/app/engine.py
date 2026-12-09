"""Decision rules. Pure functions: no database, no clock, so tests can pin the story numbers.

Two ways to see the future demand of a location:
- simple rule: it keeps using stock at its current rate (usage_per_hour);
- forecast: an hourly usage curve from the model in forecast.py, attached as Location.forecast.
Every rule below works with either; which one is used is decided by whoever builds the Locations.
"""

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
    kind: str  # "store" | "ward" | "theatre"
    usage_per_hour: float  # current rate, as measured
    safe_min: float
    next_delivery_at: datetime
    counted_at: datetime
    batches: list[Batch] = field(default_factory=list)
    typical_per_hour: float = 0.0  # the ward's normal rate
    forecast: list[float] | None = None  # expected use in each coming hour; None = simple rule
    committed_out: float = 0.0  # already promised to other transfers that haven't left yet

    @property
    def stock(self) -> float:
        return sum(b.qty for b in self.batches)

    @property
    def long_rate(self) -> float:
        """Rate for horizons of days (expiry). The forecast's view is the ward's typical rate."""
        return self.typical_per_hour if self.forecast is not None else self.usage_per_hour


def hours_between(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds() / 3600


def fmt_time(t: datetime) -> str:
    """11:00 PM style, without relying on platform-specific strftime flags."""
    hour = t.hour % 12 or 12
    return f"{hour}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def fmt_qty(q: float) -> str:
    return str(int(round(q)))


def fmt_rate(r: float) -> str:
    return fmt_qty(r) if r >= 1 else f"{r:.1f}"


def _rate_at(curve: list[float] | None, flat: float, tail: float, hour: int) -> float:
    if curve is None:
        return flat
    return curve[hour] if hour < len(curve) else tail


def use_until(stock_curve: list[float] | None, flat: float, tail: float, hours: float) -> float:
    """Sets used in the next `hours` hours."""
    if hours <= 0:
        return 0.0
    if stock_curve is None:
        return flat * hours
    whole = int(hours)
    used = sum(_rate_at(stock_curve, flat, tail, h) for h in range(whole))
    return used + (hours - whole) * _rate_at(stock_curve, flat, tail, whole)


def hours_until_empty(stock: float, curve: list[float] | None, flat: float, tail: float) -> float | None:
    """When stock runs out, in hours from now. None if it never does (no usage)."""
    if curve is None:
        return stock / flat if flat > 0 else None
    left = stock
    for h in range(24 * 365):
        rate = _rate_at(curve, flat, tail, h)
        if h >= len(curve) and rate <= 0:
            return None
        if rate >= left:
            return h + (left / rate if rate > 0 else 0)
        left -= rate
    return None


@dataclass
class Stockout:
    hours_left: float | None  # None = not using any
    runs_out_at: datetime | None
    hours_to_delivery: float
    shortfall: int  # sets missing before the next delivery
    need: float  # sets it will use until the delivery


def stockout(
    stock: float,
    usage_per_hour: float,
    now: datetime,
    delivery_at: datetime,
    curve: list[float] | None = None,
    tail_rate: float | None = None,
) -> Stockout:
    """Time to stockout and shortfall before the next delivery, by the simple rule or a forecast curve."""
    to_delivery = max(0.0, hours_between(now, delivery_at))
    tail = usage_per_hour if tail_rate is None else tail_rate
    hours_left = hours_until_empty(stock, curve, usage_per_hour, tail)
    need = use_until(curve, usage_per_hour, tail, to_delivery)
    shortfall = max(0, math.ceil(need - stock - 1e-9))
    runs_out_at = now + timedelta(hours=hours_left) if hours_left is not None else None
    return Stockout(hours_left, runs_out_at, to_delivery, shortfall, need)


def stockout_for(loc: Location, now: datetime, extra_stock: float = 0) -> Stockout:
    return stockout(
        loc.stock + extra_stock, loc.usage_per_hour, now, loc.next_delivery_at, loc.forecast, loc.typical_per_hour
    )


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


def keep_for_self(loc: Location, now: datetime) -> float:
    """Stock a donor must keep: its own use until its next delivery, its safe minimum, and what it already promised."""
    need = stockout_for(loc, now).need
    return need + loc.safe_min + loc.committed_out


def max_safe_give(loc: Location, now: datetime) -> int:
    """Most a donor can give and still cover its own use to its next delivery, plus its safe minimum."""
    return max(0, math.floor(loc.stock - keep_for_self(loc, now) + 1e-9))


def usable_before_expiry(receiver: Location, batch: Batch, qty: int, now: datetime) -> int:
    """How many of qty sets from batch the receiver would use before they expire (so none are wasted there)."""
    incoming = Batch("__incoming__", qty, batch.expires_at)
    wasted = expiry_spare([*receiver.batches, incoming], receiver.long_rate, now)[incoming.id]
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
    ruled_out: dict[str, str] = field(default_factory=dict)  # location id -> why it can't give


def _usage_line(receiver: Location, so: Stockout) -> str:
    now_rate = f"uses {fmt_rate(receiver.usage_per_hour)} an hour now"
    if receiver.forecast is None or so.hours_to_delivery <= 0:
        return f"It has {fmt_qty(receiver.stock)} left and {now_rate}."
    avg = so.need / so.hours_to_delivery
    return f"It has {fmt_qty(receiver.stock)} left and {now_rate}; the forecast expects about {fmt_rate(avg)} an hour until the delivery."


def recommend(receiver: Location, locations: list[Location], now: datetime) -> Recommendation | None:
    """Pick who should give stock to a ward that will run short. None if it won't run short."""
    so = stockout_for(receiver, now)
    if so.shortfall <= 0:
        return None

    when = fmt_time(so.runs_out_at) if so.runs_out_at else "soon"
    shortage_line = (
        f"{receiver.name} may run out at {when}, before the {fmt_time(receiver.next_delivery_at)} delivery. "
        f"{_usage_line(receiver, so)} Last counted {fmt_time(receiver.counted_at)}."
    )

    # Rank donor wards: those with stock about to expire first (two problems, one move), then the rest.
    options: list[tuple[int, int, Location, Batch, int]] = []
    ruled_out: dict[str, str] = {}
    for loc in locations:
        if loc.kind != "ward" or loc.id == receiver.id:
            continue
        safe = max_safe_give(loc, now)
        if safe < so.shortfall:
            keep = keep_for_self(loc, now)
            ruled_out[loc.id] = (
                f"{loc.name} can't give {so.shortfall}: it needs about {fmt_qty(keep)} of its {fmt_qty(loc.stock)} sets "
                f"for its own use until {fmt_time(loc.next_delivery_at)}"
                + (", its safe minimum and transfers already promised." if loc.committed_out else " and its safe minimum.")
            )
            continue
        spare = expiry_spare(loc.batches, loc.long_rate, now)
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
        else:
            ruled_out[loc.id] = f"{loc.name} has no single batch {receiver.name} could use in time."

    if options:
        options.sort(key=lambda o: (o[0], o[1]), reverse=True)
        rescued, _, donor, batch, qty = options[0]
        left = donor.stock - qty
        donor_check = (
            f"{donor.name} keeps {fmt_qty(left)} sets, enough for its own use until "
            f"{fmt_time(donor.next_delivery_at)} plus its safe minimum of {fmt_qty(donor.safe_min)}."
        )
        reasons = [f"{receiver.name} is {so.shortfall} sets short before its {fmt_time(receiver.next_delivery_at)} delivery."]
        if rescued:
            reasons.append(
                f"{donor.name} has {rescued} sets that will expire before it can use them "
                f"(it uses {fmt_rate(donor.long_rate * 24)} a day)."
            )
        tail = (
            f"Move {qty} sets from {donor.name}, which would otherwise expire unused."
            if rescued >= qty
            else f"Move {qty} sets from {donor.name}."
        )
        return Recommendation(
            to_id=receiver.id,
            from_id=donor.id,
            batch_id=batch.id,
            qty=qty,
            reasons=reasons,
            donor_check=donor_check,
            explanation=f"{shortage_line} {tail}",
            expiry_rescue=rescued,
            ruled_out=ruled_out,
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
        ruled_out=ruled_out,
    )


@dataclass
class TransferState:
    state: str  # awaiting_approval | approved | rejected | withdrawn | in_transit | delayed | last_seen | confirmed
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
    if status == "withdrawn":
        return TransferState("withdrawn", "Withdrawn", "MediMove replaced this proposal.", False)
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
    if quiet >= LAST_SEEN_AFTER_MINUTES:
        extra = f" Expected {round(expected_minutes)} min, now {round(elapsed)} min." if delayed else ""
        return TransferState("last_seen", "Last seen", f"{zone}, {fmt_time(last)}. Not marked missing.{extra}", delayed)
    if delayed:
        return TransferState(
            "delayed", "Delayed", f"Expected {round(expected_minutes)} min, now {round(elapsed)} min. Prompt the runner.", True
        )
    return TransferState("in_transit", "In transit", f"Scanned out {fmt_time(out)}. Last at {zone}.", False)
