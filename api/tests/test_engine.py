"""Pins the demo story's numbers so rule changes can't quietly break the pitch."""

from datetime import datetime, timedelta

from app import engine
from app.engine import Batch, Location

NOW = datetime(2026, 12, 8, 23, 0)
DELIVERY = datetime(2026, 12, 9, 7, 0)


def ward(id, name, usage, batches, safe_min=10):
    return Location(id, name, "ward", usage, safe_min, DELIVERY, NOW, batches)


def story():
    store = Location("store", "Central store", "store", 0, 0, DELIVERY, NOW, [Batch("S", 500, NOW + timedelta(days=365))])
    a = ward("a", "Ward A", 3, [Batch("A1", 60, NOW + timedelta(days=60))])
    b = ward("b", "Ward B", 8, [Batch("B1", 40, NOW + timedelta(days=90))])
    c = ward(
        "c",
        "Ward C",
        2 / 24,
        [Batch("C1", 60, NOW + timedelta(days=14)), Batch("C2", 60, NOW + timedelta(days=90))],
    )
    return store, a, b, c


def test_ward_b_runs_out_at_4am_and_is_24_short():
    so = engine.stockout(40, 8, NOW, DELIVERY)
    assert so.hours_left == 5
    assert so.runs_out_at == datetime(2026, 12, 9, 4, 0)
    assert so.shortfall == 24


def test_ward_c_has_32_sets_expiring_unused():
    _, _, _, c = story()
    spare = engine.expiry_spare(c.batches, c.usage_per_hour, NOW)
    assert spare == {"C1": 32, "C2": 0}


def test_recommends_32_sets_from_c_to_b():
    store, a, b, c = story()
    rec = engine.recommend(b, [store, a, b, c], NOW)
    assert rec is not None
    assert (rec.from_id, rec.to_id, rec.batch_id, rec.qty, rec.expiry_rescue) == ("c", "b", "C1", 32, 32)
    assert "Ward B may run out at 4:00 AM" in rec.explanation
    assert "Move 32 sets from Ward C" in rec.explanation


def test_after_transfer_ward_b_lasts_past_8am():
    so = engine.stockout(40 + 32, 8, NOW, DELIVERY)
    assert so.shortfall == 0
    assert so.runs_out_at == datetime(2026, 12, 9, 8, 0)


def test_no_recommendation_when_ward_is_fine():
    store, a, b, c = story()
    assert engine.recommend(a, [store, a, b, c], NOW) is None


def test_says_no_to_unsafe_donor_and_uses_central_store():
    store = Location("store", "Central store", "store", 0, 0, DELIVERY, NOW, [Batch("S", 500, NOW + timedelta(days=365))])
    b = ward("b", "Ward B", 8, [Batch("B1", 40, NOW + timedelta(days=90))])
    # Ward C has only 30 sets, uses 2 an hour: giving 24 would leave it short.
    c = ward("c", "Ward C", 2, [Batch("C1", 30, NOW + timedelta(days=14))])
    rec = engine.recommend(b, [store, b, c], NOW)
    assert rec is not None
    assert rec.from_id == "store"
    assert rec.qty == 24
    assert "No ward can safely spare" in rec.explanation


def test_signal_gap_shows_last_seen_not_lost():
    out = datetime(2026, 12, 8, 23, 10)
    lift = datetime(2026, 12, 8, 23, 14)
    st = engine.transfer_state("in_transit", datetime(2026, 12, 8, 23, 24), out, None, lift, "Level 3 lift")
    assert st.state == "last_seen"
    assert "Level 3 lift, 11:14 PM" in st.detail
    assert "lost" not in st.label.lower()
    assert st.delayed  # 14 min for a 5-min run


def test_delayed_when_run_overdue_but_still_reporting():
    out = datetime(2026, 12, 8, 23, 10)
    st = engine.transfer_state(
        "in_transit", datetime(2026, 12, 8, 23, 23), out, None, datetime(2026, 12, 8, 23, 21), "Corridor"
    )
    assert st.state == "delayed"


def test_in_transit_when_on_time():
    out = datetime(2026, 12, 8, 23, 10)
    st = engine.transfer_state("in_transit", datetime(2026, 12, 8, 23, 12), out, None, out, "Ward C")
    assert st.state == "in_transit"
