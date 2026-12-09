"""Day 4: top-ups, purchase orders, stock counts, par levels, alerts, expiry list."""

from datetime import date, timedelta

import pytest

pytestmark = pytest.mark.usefixtures("reseed")

NURSE = {"X-Actor-Role": "nurse", "X-Actor-Name": "Aina"}
STORE = {"X-Actor-Role": "storekeeper", "X-Actor-Name": "Siti"}
SUPER = {"X-Actor-Role": "supervisor", "X-Actor-Name": "Night supervisor"}
RUNNER = {"X-Actor-Role": "runner", "X-Actor-Name": "Ravi"}


def ids(client):
    locs = {l["code"]: l["id"] for l in client.get("/locations").json()}
    items = {i["sku"]: i["id"] for i in client.get("/items").json()}
    return locs, items


def row(client, item_id, code):
    return next((l for l in client.get(f"/items/{item_id}").json()["locations"] if l["location_code"] == code), None)


def alert_keys(client):
    return {(a["kind"], a["location_id"], a["item_id"]) for a in client.get("/alerts").json()}


def test_below_min_is_suggested_topped_up_and_the_alert_closes(client):
    locs, items = ids(client)
    sku = items["SY-002"]
    ward = row(client, sku, "WARD-A")
    assert ward["status"] == "low"
    assert ("low", locs["WARD-A"], sku) in alert_keys(client)

    sugg = next(s for s in client.get("/top-ups/suggestions").json() if s["location_id"] == locs["WARD-A"] and s["item_id"] == sku)
    # Anything already on its way (including a MediMove suggestion) is not suggested twice.
    assert sugg["urgent"] and sugg["qty"] == ward["par_qty"] - ward["qty"] - sugg["incoming"]

    assert client.post("/top-ups", headers=NURSE, json={"lines": [sugg]}).status_code == 403
    r = client.post("/top-ups", headers=STORE, json={"lines": [sugg]})
    assert r.status_code == 201, r.text
    t = r.json()["transfers"][0]
    assert (t["kind"], t["status"]) == ("top_up", "approved")
    # Already on its way: no longer suggested.
    assert not any(s["location_id"] == locs["WARD-A"] and s["item_id"] == sku for s in client.get("/top-ups/suggestions").json())

    client.post(f"/transfers/{t['id']}/events", headers=RUNNER, json={"kind": "scan_out", "code": "MM:L:STORE"})
    client.post(f"/transfers/{t['id']}/events", headers=RUNNER, json={"kind": "scan_in", "code": "MM:L:WARD-A"})
    after = row(client, sku, "WARD-A")
    assert after["qty"] == after["par_qty"] and after["status"] != "low"
    assert ("low", locs["WARD-A"], sku) not in alert_keys(client)


def test_purchase_order_from_suggestion_to_received(client):
    locs, items = ids(client)
    n95 = items["PPE-005"]
    sugg = next(s for s in client.get("/purchase-orders/suggestions").json() if s["item_id"] == n95)
    assert sugg["in_store"] < sugg["reorder_point"] and sugg["qty"] > 0
    assert ("reorder", None, n95) in alert_keys(client)

    r = client.post("/purchase-orders", headers=STORE, json={
        "supplier_id": sugg["supplier_id"], "lines": [{"item_id": n95, "qty": sugg["qty"]}],
    })
    assert r.status_code == 201, r.text
    po = r.json()
    assert po["status"] == "draft" and po["number"].startswith("PO-")
    # Ordered (even as a draft) counts as on order: no longer suggested.
    assert not any(s["item_id"] == n95 for s in client.get("/purchase-orders/suggestions").json())

    expiry = (date.today() + timedelta(days=700)).isoformat()
    line = {"item_id": n95, "lot_number": "N95-PO-1", "expires_on": expiry, "qty": 10, "po_line_id": po["lines"][0]["id"]}
    receipt = {"supplier_id": po["supplier_id"], "location_id": locs["STORE"], "po_id": po["id"], "lines": [line]}
    r = client.post("/receipts", headers=STORE, json=receipt)
    assert r.status_code == 409 and "sent orders" in r.json()["detail"]

    sent = client.post(f"/purchase-orders/{po['id']}/send", headers=STORE).json()
    assert sent["status"] == "sent" and sent["expected_on"]
    assert client.post("/receipts", headers=STORE, json=receipt).status_code == 201
    assert client.get(f"/purchase-orders/{po['id']}").json()["status"] == "partly_received"

    rest = {**line, "lot_number": "N95-PO-2", "qty": sugg["qty"] - 10}
    assert client.post("/receipts", headers=STORE, json={**receipt, "lines": [rest]}).status_code == 201
    done = client.get(f"/purchase-orders/{po['id']}").json()
    assert done["status"] == "received" and done["lines"][0]["qty_received"] == sugg["qty"]
    assert ("reorder", None, n95) not in alert_keys(client)


def test_receipt_must_match_the_po_supplier_and_items(client):
    locs, items = ids(client)
    suppliers = client.get("/suppliers").json()
    po = client.post("/purchase-orders", headers=STORE, json={
        "supplier_id": suppliers[0]["id"], "lines": [{"item_id": items["SY-001"], "qty": 50}],
    }).json()
    client.post(f"/purchase-orders/{po['id']}/send", headers=STORE)
    expiry = (date.today() + timedelta(days=500)).isoformat()
    other = next(s for s in suppliers if s["id"] != po["supplier_id"])
    base = {"location_id": locs["STORE"], "po_id": po["id"]}
    r = client.post("/receipts", headers=STORE, json={**base, "supplier_id": other["id"], "lines": [
        {"item_id": items["SY-001"], "lot_number": "X1", "expires_on": expiry, "qty": 5}]})
    assert r.status_code == 409 and "not" in r.json()["detail"]
    r = client.post("/receipts", headers=STORE, json={**base, "supplier_id": po["supplier_id"], "lines": [
        {"item_id": items["WC-001"], "lot_number": "X2", "expires_on": expiry, "qty": 5}]})
    assert r.status_code == 409 and "is not on" in r.json()["detail"]


def _count_with(client, code, change):
    """Start a count at code, record every lot as expected except one changed by `change`."""
    locs, _ = ids(client)
    c = client.post("/counts", headers=NURSE, json={"location_id": locs[code]}).json()
    lines = {str(l["id"]): l["expected_qty"] for l in c["lines"]}
    target = max(c["lines"], key=lambda l: l["expected_qty"])
    lines[str(target["id"])] = target["expected_qty"] + change
    client.put(f"/counts/{c['id']}", headers=NURSE, json={"lines": lines})
    return c, target


def test_small_count_difference_is_corrected_automatically(client):
    c, target = _count_with(client, "WARD-D", -1)
    before = row(client, target["item_id"], "WARD-D")["qty"]
    r = client.post(f"/counts/{c['id']}/submit", headers=NURSE).json()
    assert r["status"] == "approved" and "tolerance" in r["note"]
    assert row(client, target["item_id"], "WARD-D")["qty"] == before - 1


def test_big_count_difference_waits_for_a_supervisor(client):
    locs, _ = ids(client)
    c, target = _count_with(client, "WARD-C", -10)
    before = row(client, target["item_id"], "WARD-C")["qty"]
    r = client.post(f"/counts/{c['id']}/submit", headers=NURSE).json()
    assert r["status"] == "submitted"
    assert ("count_variance", locs["WARD-C"], None) in alert_keys(client)
    assert row(client, target["item_id"], "WARD-C")["qty"] == before  # nothing changed yet

    assert client.post(f"/counts/{c['id']}/approve", headers=NURSE).status_code == 403
    assert client.post(f"/counts/{c['id']}/reject", headers=SUPER, json={}).status_code == 409
    r = client.post(f"/counts/{c['id']}/approve", headers=SUPER, json={"note": "Checked: box damaged"})
    assert r.json()["status"] == "approved"
    assert row(client, target["item_id"], "WARD-C")["qty"] == before - 10
    moves = client.get(f"/movements?item_id={target['item_id']}&limit=1").json()
    assert moves[0]["kind"] == "count" and moves[0]["reference"] == c["number"]
    assert ("count_variance", locs["WARD-C"], None) not in alert_keys(client)


def test_cannot_submit_until_every_lot_is_counted_or_start_twice(client):
    locs, _ = ids(client)
    c = client.post("/counts", headers=NURSE, json={"location_id": locs["ICU"]}).json()
    assert client.post("/counts", headers=NURSE, json={"location_id": locs["ICU"]}).status_code == 409
    r = client.post(f"/counts/{c['id']}/submit", headers=NURSE)
    assert r.status_code == 409 and "not counted yet" in r.json()["detail"]


def test_par_levels_only_by_supervisor_and_in_order(client):
    locs, items = ids(client)
    p = next(p for p in client.get(f"/par-levels?location_id={locs['WARD-B']}").json() if p["item_id"] == items["IV-001"])
    assert client.put(f"/par-levels/{p['id']}", headers=NURSE, json={"min_qty": 1, "par_qty": 2, "max_qty": 3}).status_code == 403
    assert client.put(f"/par-levels/{p['id']}", headers=SUPER, json={"min_qty": 9, "par_qty": 5, "max_qty": 6}).status_code == 409
    r = client.put(f"/par-levels/{p['id']}", headers=SUPER, json={"min_qty": 30, "par_qty": 70, "max_qty": 110})
    assert r.status_code == 200 and r.json()["par_qty"] == 70


def test_expiry_list_and_seeded_alerts(client):
    locs, items = ids(client)
    lots = client.get("/expiry?days=30").json()
    assert lots[0]["days_to_expiry"] < 0  # expired first
    assert any(l["sku"] == "IV-001" and l["location_name"].startswith("Ward C") and l["days_to_expiry"] == 14 for l in lots)
    keys = alert_keys(client)
    assert ("expired", locs["WARD-A"], items["WC-001"]) in keys
    assert ("out", locs["WARD-D"], items["CT-003"]) in keys


def test_ledger_still_matches_balances(session):
    from test_ledger import test_seed_balances_match_the_ledger

    test_seed_balances_match_the_ledger(session)
