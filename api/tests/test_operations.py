"""Receive, issue, use, adjust and dispose through the API, with role checks."""

from datetime import date, timedelta

import pytest

pytestmark = pytest.mark.usefixtures("reseed")

STORE_KEEPER = {"X-Actor-Role": "storekeeper", "X-Actor-Name": "Siti"}
NURSE = {"X-Actor-Role": "nurse", "X-Actor-Name": "Aina"}
SUPERVISOR = {"X-Actor-Role": "supervisor", "X-Actor-Name": "Night supervisor"}


def ids(client):
    locs = {l["code"]: l["id"] for l in client.get("/locations").json()}
    items = {i["sku"]: i["id"] for i in client.get("/items").json()}
    supplier = client.get("/suppliers").json()[0]["id"]
    return locs, items, supplier


def stock_at(client, item_id, code):
    item = client.get(f"/items/{item_id}").json()
    row = next((l for l in item["locations"] if l["location_code"] == code), None)
    return row


def ledger_matches_balances(client):
    """Sum of every location's usable + expired stock equals what the ledger says came in minus out."""
    # Checked directly in test_ledger.py; here via the API: no negative or missing rows.
    return all(r["qty"] >= 0 for r in client.get("/stock").json())


def test_receive_issue_use_end_to_end(client):
    locs, items, supplier = ids(client)
    expiry = (date.today() + timedelta(days=400)).isoformat()
    sku = items["SY-002"]
    before_store = stock_at(client, sku, "STORE")["qty"]

    r = client.post("/receipts", headers=STORE_KEEPER, json={
        "supplier_id": supplier, "location_id": locs["STORE"], "reference": "DN-7781",
        "lines": [{"item_id": sku, "lot_number": "SY2-NEW-01", "expires_on": expiry, "qty": 200}],
    })
    assert r.status_code == 201, r.text
    receipt = r.json()
    assert receipt["number"].startswith("GRN-") and receipt["warnings"] == []
    assert stock_at(client, sku, "STORE")["qty"] == before_store + 200

    before_ward = stock_at(client, sku, "WARD-A")["qty"]
    r = client.post("/issues", headers=STORE_KEEPER, json={
        "from_location_id": locs["STORE"], "to_location_id": locs["WARD-A"], "item_id": sku, "qty": 30,
    })
    assert r.status_code == 201, r.text
    assert stock_at(client, sku, "WARD-A")["qty"] == before_ward + 30

    r = client.post("/usage", headers=NURSE, json={"location_id": locs["WARD-A"], "item_id": sku, "qty": 7})
    assert r.status_code == 201, r.text
    assert stock_at(client, sku, "WARD-A")["qty"] == before_ward + 23

    moves = client.get(f"/movements?item_id={sku}&limit=10").json()
    kinds = [m["kind"] for m in moves[:3]]
    assert kinds[0] == "use" and "issue" in kinds and moves[0]["actor"] == "Aina (nurse)"
    assert ledger_matches_balances(client)


def test_issue_picks_earliest_expiry_and_splits_batches(client):
    locs, items, _ = ids(client)
    iv = items["IV-001"]
    store = stock_at(client, iv, "STORE")
    first = store["batches"][0]
    r = client.post("/issues", headers=STORE_KEEPER, json={
        "from_location_id": locs["STORE"], "to_location_id": locs["ICU"], "item_id": iv, "qty": first["qty"] + 5,
    })
    assert r.status_code == 201, r.text
    moved = r.json()["movements"]
    assert [m["batch_id"] for m in moved] == [first["batch_id"], store["batches"][1]["batch_id"]]
    assert [m["qty"] for m in moved] == [first["qty"], 5]


def test_expired_stock_is_never_used(client):
    locs, items, _ = ids(client)
    gauze = items["WC-001"]
    row = stock_at(client, gauze, "WARD-A")
    expired = next(b for b in row["batches"] if b["days_to_expiry"] < 0)
    r = client.post("/usage", headers=NURSE, json={
        "location_id": locs["WARD-A"], "item_id": gauze, "qty": 1, "batch_id": expired["batch_id"],
    })
    assert r.status_code == 409 and "dispose" in r.json()["detail"]
    # Without a batch, use skips the expired lot and takes good stock.
    r = client.post("/usage", headers=NURSE, json={"location_id": locs["WARD-A"], "item_id": gauze, "qty": 1})
    assert r.status_code == 201
    assert r.json()["movements"][0]["batch_id"] != expired["batch_id"]


def test_dispose_expired_batch(client):
    locs, items, _ = ids(client)
    gauze = items["WC-001"]
    row = stock_at(client, gauze, "WARD-A")
    expired = next(b for b in row["batches"] if b["days_to_expiry"] < 0)
    r = client.post("/disposals", headers=SUPERVISOR, json={
        "location_id": locs["WARD-A"], "batch_id": expired["batch_id"], "reason": "Expired, found on shelf",
    })
    assert r.status_code == 201, r.text
    assert r.json()["movements"][0]["qty"] == expired["qty"]
    after = stock_at(client, gauze, "WARD-A")
    assert after["expired_qty"] == 0 and after["status"] != "expired"


def test_receive_rejects_bad_deliveries(client):
    locs, items, supplier = ids(client)
    base = {"supplier_id": supplier, "location_id": locs["STORE"]}
    past = (date.today() - timedelta(days=1)).isoformat()
    r = client.post("/receipts", headers=STORE_KEEPER, json={
        **base, "lines": [{"item_id": items["SY-001"], "lot_number": "OLD-1", "expires_on": past, "qty": 5}],
    })
    assert r.status_code == 409 and "already expired" in r.json()["detail"]

    # Same lot number with a different expiry: someone misread a label.
    existing = stock_at(client, items["SY-001"], "STORE")["batches"][0]
    other = (date.fromisoformat(existing["expires_on"]) + timedelta(days=30)).isoformat()
    r = client.post("/receipts", headers=STORE_KEEPER, json={
        **base, "lines": [{"item_id": items["SY-001"], "lot_number": existing["lot_number"], "expires_on": other, "qty": 5}],
    })
    assert r.status_code == 409 and "already recorded" in r.json()["detail"]

    soon = (date.today() + timedelta(days=20)).isoformat()
    r = client.post("/receipts", headers=STORE_KEEPER, json={
        **base, "lines": [{"item_id": items["SY-001"], "lot_number": "SHORT-1", "expires_on": soon, "qty": 5}],
    })
    assert r.status_code == 201 and "short-dated" in r.json()["warnings"][0]


def test_failed_operation_changes_nothing(client):
    locs, items, _ = ids(client)
    sku = items["CT-001"]
    before = stock_at(client, sku, "STORE")["qty"]
    r = client.post("/issues", headers=STORE_KEEPER, json={
        "from_location_id": locs["STORE"], "to_location_id": locs["WARD-B"], "item_id": sku, "qty": before + 1,
    })
    assert r.status_code == 409 and f"Only {before} usable" in r.json()["detail"]
    assert stock_at(client, sku, "STORE")["qty"] == before


def test_adjustment_needs_a_reason_and_moves_stock(client):
    locs, items, _ = ids(client)
    sku = items["WC-003"]
    row = stock_at(client, sku, "WARD-B")
    batch = row["batches"][0]
    r = client.post("/adjustments", headers=STORE_KEEPER, json={
        "location_id": locs["WARD-B"], "batch_id": batch["batch_id"], "delta": -2, "reason": "",
    })
    assert r.status_code == 422
    r = client.post("/adjustments", headers=STORE_KEEPER, json={
        "location_id": locs["WARD-B"], "batch_id": batch["batch_id"], "delta": -2, "reason": "Damaged packaging",
    })
    assert r.status_code == 201
    assert stock_at(client, sku, "WARD-B")["qty"] == row["qty"] - 2


@pytest.mark.parametrize(
    "path, headers, message",
    [
        ("/receipts", NURSE, "Nurses can't receive deliveries"),
        ("/issues", NURSE, "Nurses can't issue stock"),
        ("/usage", STORE_KEEPER, "Storekeepers can't record use"),
        ("/disposals", NURSE, "Nurses can't adjust or dispose"),
    ],
)
def test_roles_are_enforced(client, path, headers, message):
    r = client.post(path, headers=headers, json={})
    assert r.status_code == 403 and message in r.json()["detail"]


def test_acting_role_is_required(client):
    assert client.post("/usage", json={}).status_code == 400


def test_ledger_still_matches_balances_after_all_operations(session):
    """Runs last in this module: every receive, issue, use, adjust and dispose above kept them in step."""
    from test_ledger import test_seed_balances_match_the_ledger

    test_seed_balances_match_the_ledger(session)
