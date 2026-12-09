"""Reset the database to the demo starting point.

    python -m app.seed

Wipes every table, then loads suppliers, locations, items and par levels, posts opening stock
through the ledger (so balances and movements agree), and generates 90 days of simulated usage
history. Deterministic: the same data every run.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from app import clock, ledger, seed_data as d
from app.db import Base, SessionLocal
from app.models import Batch, Item, Location, ParLevel, Supplier, UsageDaily

OPENING_REASON = "Opening stock at go-live (demo data)"


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    if lam > 30:  # normal approximation is plenty for demo data
        return max(0, round(rng.gauss(lam, math.sqrt(lam))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def reset(session: Session) -> None:
    names = ", ".join(t.name for t in Base.metadata.sorted_tables)
    session.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


def run(session: Session) -> dict[str, int]:
    from app import forecast

    forecast.reset()  # the model was trained on the data being replaced
    rng = random.Random(2026)
    today = clock.today()
    go_live = clock.now() - timedelta(days=1)
    reset(session)

    suppliers = [Supplier(name=n, phone=p, email=e, lead_time_days=lt) for n, p, e, lt in d.SUPPLIERS]
    session.add_all(suppliers)
    locations = {
        code: Location(code=code, name=name, kind=kind, map_x=x, map_y=y)
        for code, name, kind, x, y, _ in d.LOCATIONS
    }
    session.add_all(locations.values())
    session.flush()
    factors = {code: f for code, *_, f in d.LOCATIONS}

    items: dict[str, Item] = {}
    specs = {}
    for i, (sku, name, cat, unit, pack, cost, sup, use, shelf, used_in) in enumerate(d.ITEMS):
        items[sku] = Item(
            sku=sku,
            name=name,
            category=cat,
            unit=unit,
            pack_size=pack,
            unit_cost=Decimal(str(cost)),
            barcode=f"9550000{i + 1:06d}",  # made-up, EAN-13 style
            default_supplier_id=suppliers[sup].id,
        )
        specs[sku] = (use, shelf, used_in, sup)
    session.add_all(items.values())
    session.flush()

    # Par levels: what each location should hold, from how much it typically uses.
    pars: dict[tuple[str, str], ParLevel] = {}
    for code, loc in locations.items():
        if loc.kind in ("store", "transit"):
            continue
        for sku, item in items.items():
            use, _, used_in, _ = specs[sku]
            if used_in is not None and loc.kind not in used_in:
                continue
            daily = use * factors[code]
            if (code, sku) == (d.STORY["donor"], d.STORY["item"]):
                daily = 2  # Ward C barely uses IV sets: the story's surplus
            mn = max(1, math.ceil(daily * d.MIN_DAYS))
            par = max(mn, math.ceil(daily * d.PAR_DAYS))
            mx = max(par, math.ceil(daily * d.MAX_DAYS))
            pars[(code, sku)] = ParLevel(
                location_id=loc.id, item_id=item.id, min_qty=mn, par_qty=par, max_qty=mx,
                typical_daily_use=Decimal(str(round(daily, 2))),
            )
    session.add_all(pars.values())
    session.flush()

    # Batches: two in the store per item; wards hold stock from the earlier one (picked FEFO).
    lot_seq = iter(range(1, 10_000))

    def new_batch(item: Item, days_to_expiry: int) -> Batch:
        sup = specs[item.sku][3]
        b = Batch(
            item_id=item.id,
            lot_number=f"{item.sku}-L{next(lot_seq):04d}",
            expires_on=today + timedelta(days=days_to_expiry),
            supplier_id=suppliers[sup].id,
            received_on=today - timedelta(days=rng.randint(10, 60)),
        )
        session.add(b)
        session.flush()
        return b

    def opening(code: str, batch: Batch, qty: int) -> None:
        if qty > 0:
            ledger.post(
                session, kind="opening", batch_id=batch.id, qty=qty, actor=ledger.SYSTEM,
                to_location_id=locations[code].id, reason=OPENING_REASON, occurred_at=go_live,
            )

    scenarios = {(loc, sku): (kind, detail) for loc, sku, kind, detail in d.SCENARIOS}
    for sku, item in items.items():
        _, shelf, _, _ = specs[sku]
        early = new_batch(item, int(shelf * rng.uniform(0.3, 0.55)))
        late = new_batch(item, int(shelf * rng.uniform(0.7, 1.0)))
        hospital_daily = sum(float(p.typical_daily_use) for (c, s), p in pars.items() if s == sku)
        store_qty = max(4, math.ceil(hospital_daily * d.STORE_DAYS))
        store_kind, store_detail = {(l, s): (k, x) for l, s, k, x in d.SCENARIOS}.get(("STORE", sku), (None, None))
        if store_kind == "store_low":
            store_qty = max(4, math.ceil(store_qty * store_detail))
        opening("STORE", early, math.ceil(store_qty * 0.4))
        opening("STORE", late, store_qty - math.ceil(store_qty * 0.4))

        for (code, s), par in pars.items():
            if s != sku or (code, sku) == (d.STORY["donor"], d.STORY["item"]):
                continue
            kind, detail = scenarios.get((code, sku), (None, None))
            if kind == "out":
                continue
            if kind == "low":
                qty = math.floor(par.min_qty * detail)
            else:
                qty = round(par.par_qty * rng.uniform(0.6, 1.0))
            opening(code, early, max(qty, 0 if kind == "low" else 1))

        for (code, s), (kind, detail) in scenarios.items():
            if s != sku:
                continue
            if kind == "expired":
                opening(code, new_batch(item, -detail), max(2, round(pars[(code, sku)].par_qty * 0.3)))
            elif kind == "expiring":
                base = pars[(code, sku)].par_qty if (code, sku) in pars else store_qty
                opening(code, new_batch(item, detail), max(2, round(base * 0.5)))

    # The story: Ward C's surplus IV sets, one batch close to expiry.
    story_item = items[d.STORY["item"]]
    for qty, days in d.STORY["donor_batches"]:
        opening(d.STORY["donor"], new_batch(story_item, days), qty)

    # 90 days of simulated daily usage per location and item (forecast training data).
    rows = []
    for (code, sku), par in pars.items():
        lam = float(par.typical_daily_use)
        surge, surge_left = 1.0, 0
        for back in range(d.HISTORY_DAYS, 0, -1):
            day: date = today - timedelta(days=back)
            if surge_left == 0 and rng.random() < 0.02:
                surge, surge_left = rng.uniform(1.5, 2.5), rng.randint(2, 5)
            weekday = 0.85 if day.weekday() >= 5 else 1.0
            rows.append(
                {
                    "location_id": locations[code].id,
                    "item_id": items[sku].id,
                    "day": day,
                    "qty": _poisson(rng, lam * weekday * (surge if surge_left else 1.0)),
                }
            )
            if surge_left:
                surge_left -= 1
    # One multi-row INSERT per chunk: pg8000 would otherwise send 18k rows one at a time.
    for start in range(0, len(rows), 2000):
        session.execute(insert(UsageDaily).values(rows[start : start + 2000]))
    session.commit()

    return {
        "suppliers": len(suppliers),
        "locations": len(locations),
        "items": len(items),
        "par_levels": len(pars),
        "usage_days": len(rows),
    }


if __name__ == "__main__":
    import sys

    from app.models import Item

    with SessionLocal() as s:
        # --if-empty: for a server's start command, so a restart never wipes real changes.
        if "--if-empty" in sys.argv and s.scalar(select(func.count()).select_from(Item)):
            print("Seed skipped: the database already has data.")
        else:
            print("Seeded:", run(s))
