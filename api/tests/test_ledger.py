import pytest
from sqlalchemy import select, text

from app import ledger
from app.models import Batch, Item, Location, StockBalance


def loc(session, code):
    return session.scalars(select(Location).where(Location.code == code)).one()


def balance(session, location, batch):
    b = session.scalars(
        select(StockBalance).where(StockBalance.location_id == location.id, StockBalance.batch_id == batch.id)
    ).first()
    return b.qty if b else 0


def store_batch(session, sku="SY-001"):
    item = session.scalars(select(Item).where(Item.sku == sku)).one()
    store = loc(session, "STORE")
    return ledger.fefo_batches(session, store.id, item.id)[0].batch


NURSE = ledger.Actor("nurse", "Aina")


def test_seed_balances_match_the_ledger(session):
    mismatches = session.execute(
        text(
            """
            WITH led AS (
              SELECT loc, batch_id, SUM(q) q FROM (
                SELECT to_location_id loc, batch_id, qty q FROM movements WHERE to_location_id IS NOT NULL
                UNION ALL SELECT from_location_id, batch_id, -qty FROM movements WHERE from_location_id IS NOT NULL
              ) x GROUP BY 1, 2)
            SELECT count(*) FROM stock_balances b
            FULL JOIN led ON led.loc = b.location_id AND led.batch_id = b.batch_id
            WHERE coalesce(b.qty, 0) <> coalesce(led.q, 0)
            """
        )
    ).scalar()
    assert mismatches == 0


def test_issue_moves_stock_between_locations(session):
    store, ward = loc(session, "STORE"), loc(session, "WARD-B")
    batch = store_batch(session)
    before = balance(session, store, batch), balance(session, ward, batch)
    m = ledger.post(session, kind="issue", batch_id=batch.id, qty=5, actor=NURSE,
                    from_location_id=store.id, to_location_id=ward.id)
    assert (m.kind, m.qty, m.actor_name) == ("issue", 5, "Aina")
    assert balance(session, store, batch) == before[0] - 5
    assert balance(session, ward, batch) == before[1] + 5


def test_cannot_take_more_than_there_is(session):
    store = loc(session, "STORE")
    batch = store_batch(session)
    have = balance(session, store, batch)
    with pytest.raises(ledger.LedgerError, match=f"Only {have}"):
        ledger.post(session, kind="use", batch_id=batch.id, qty=have + 1, actor=NURSE, from_location_id=store.id)
    assert balance(session, store, batch) == have


@pytest.mark.parametrize(
    "kind, from_code, to_code, message",
    [
        ("use", None, "WARD-A", "needs a location the stock comes from"),
        ("receive", "WARD-A", "STORE", "can't take stock from"),
        ("transfer", "WARD-A", None, "needs a location the stock goes to"),
        ("transfer", "WARD-A", "WARD-A", "same location"),
        ("adjust", "WARD-A", "WARD-B", "not both"),
        ("teleport", "WARD-A", "WARD-B", "Unknown movement kind"),
    ],
)
def test_movement_direction_rules(session, kind, from_code, to_code, message):
    batch = store_batch(session)
    with pytest.raises(ledger.LedgerError, match=message):
        ledger.post(
            session, kind=kind, batch_id=batch.id, qty=1, actor=NURSE,
            from_location_id=loc(session, from_code).id if from_code else None,
            to_location_id=loc(session, to_code).id if to_code else None,
        )


def test_fefo_puts_the_earliest_expiry_first(session):
    ward_c = loc(session, "WARD-C")
    item = session.scalars(select(Item).where(Item.sku == "IV-001")).one()
    expiries = [b.batch.expires_on for b in ledger.fefo_batches(session, ward_c.id, item.id)]
    assert expiries == sorted(expiries) and len(expiries) == 2


def test_quantity_must_be_positive(session):
    batch = session.scalars(select(Batch)).first()
    with pytest.raises(ledger.LedgerError, match="more than zero"):
        ledger.post(session, kind="receive", batch_id=batch.id, qty=0, actor=NURSE,
                    to_location_id=loc(session, "STORE").id)
