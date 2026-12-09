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
    d = ward("d", "Ward D", 4, [Batch("D1", 70, NOW + timedelta(days=45))])
    return store, a, b, c, d


def test_ward_b_runs_out_at_4am_and_is_24_short():
    so = engine.stockout(40, 8, NOW, DELIVERY)
    assert so.hours_left == 5
    assert so.runs_out_at == datetime(2026, 12, 9, 4, 0)
    assert so.shortfall == 24


def test_ward_c_has_32_sets_expiring_unused():
    *_, c, _ = story()
    spare = engine.expiry_spare(c.batches, c.usage_per_hour, NOW)
    assert spare == {"C1": 32, "C2": 0}


def test_recommends_32_sets_from_c_to_b():
    store, a, b, c, d = story()
    # Ward D could also spare 24, but Ward C wins because its stock would otherwise expire.
    rec = engine.recommend(b, [store, a, b, c, d], NOW)
    assert rec is not None
    assert (rec.from_id, rec.to_id, rec.batch_id, rec.qty, rec.expiry_rescue) == ("c", "b", "C1", 32, 32)
    assert "Ward B may run out at 4:00 AM" in rec.explanation
    assert "Move 32 sets from Ward C" in rec.explanation


def test_after_transfer_ward_b_lasts_past_8am():
    so = engine.stockout(40 + 32, 8, NOW, DELIVERY)
    assert so.shortfall == 0
    assert so.runs_out_at == datetime(2026, 12, 9, 8, 0)


def test_no_recommendation_when_ward_is_fine():
    store, a, b, c, d = story()
    assert engine.recommend(a, [store, a, b, c, d], NOW) is None
    assert engine.recommend(d, [store, a, b, c, d], NOW) is None


def test_without_expiring_stock_picks_ward_that_can_spare_most():
    store, a, b, _, d = story()
    # Ward A can safely give 26 (60 - 3x8 - 10), Ward D 28 (70 - 4x8 - 10).
    rec = engine.recommend(b, [store, a, b, d], NOW)
    assert rec is not None
    assert (rec.from_id, rec.qty, rec.expiry_rescue) == ("d", 24, 0)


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


def test_does_not_send_stock_the_receiver_cannot_use_before_it_expires():
    store = Location("store", "Central store", "store", 0, 0, DELIVERY, NOW, [Batch("S", 500, NOW + timedelta(days=365))])
    # Ward B needs 24. Ward C's spare batch expires in 6 hours: Ward B (8 an hour) can use only 48 of it
    # in that time, so moving all 60 would just move the waste.
    b = ward("b", "Ward B", 8, [Batch("B1", 40, NOW + timedelta(days=90))])
    c = ward("c", "Ward C", 0.5, [Batch("C1", 60, NOW + timedelta(hours=6)), Batch("C2", 60, NOW + timedelta(days=90))])
    rec = engine.recommend(b, [store, b, c], NOW)
    assert rec is not None
    assert (rec.from_id, rec.batch_id, rec.qty) == ("c", "C1", 48)


def test_uses_a_later_batch_when_the_first_is_too_small():
    store = Location("store", "Central store", "store", 0, 0, DELIVERY, NOW, [Batch("S", 500, NOW + timedelta(days=365))])
    b = ward("b", "Ward B", 8, [Batch("B1", 40, NOW + timedelta(days=90))])
    d = ward("d", "Ward D", 1, [Batch("D1", 10, NOW + timedelta(days=30)), Batch("D2", 60, NOW + timedelta(days=60))])
    rec = engine.recommend(b, [store, b, d], NOW)
    assert rec is not None
    assert (rec.from_id, rec.batch_id, rec.qty) == ("d", "D2", 24)


def test_forecast_curve_drives_stockout_and_shortfall():
    # 40 sets; the forecast expects 5 an hour for 8 hours, then 2.
    so = engine.stockout(40, 8, NOW, DELIVERY, curve=[5.0] * 8 + [2.0] * 16, tail_rate=2)
    assert so.hours_left == 8
    assert so.need == 40
    assert so.shortfall == 0
    so = engine.stockout(40, 8, NOW, DELIVERY, curve=[6.0] * 24, tail_rate=2)
    assert so.shortfall == 8


def test_stock_already_promised_is_not_offered_twice():
    store, a, b, c, d = story()
    c.committed_out = 100  # Ward C already promised most of its stock elsewhere
    rec = engine.recommend(b, [store, a, b, c, d], NOW)
    assert rec is not None
    assert rec.from_id != "c"
    assert "transfers already promised" in rec.ruled_out["c"]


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
