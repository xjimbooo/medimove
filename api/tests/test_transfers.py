"""Transfers: request, approve, scan out, in transit, scan in; offline replays; live updates."""

from datetime import datetime, timedelta

import pytest

from app import clock

pytestmark = pytest.mark.usefixtures("reseed")

NURSE = {"X-Actor-Role": "nurse", "X-Actor-Name": "Aina"}
STORE = {"X-Actor-Role": "storekeeper", "X-Actor-Name": "Siti"}
SUPER = {"X-Actor-Role": "supervisor", "X-Actor-Name": "Night supervisor"}
RUNNER = {"X-Actor-Role": "runner", "X-Actor-Name": "Ravi"}


def ids(client):
    locs = {l["code"]: l["id"] for l in client.get("/locations?include_transit=true").json()}
    items = {i["sku"]: i["id"] for i in client.get("/items").json()}
    return locs, items


def qty_at(client, item_id, code):
    row = next((l for l in client.get(f"/items/{item_id}").json()["locations"] if l["location_code"] == code), None)
    return row["qty"] if row else 0


def request(client, frm, to, item, qty, headers=NURSE):
    r = client.post("/transfers", headers=headers, json={
        "from_location_id": frm, "to_location_id": to, "item_id": item, "qty": qty, "reason": "test",
    })
    assert r.status_code == 201, r.text
    return r.json()


def scan(client, tid, kind, headers=RUNNER, **extra):
    return client.post(f"/transfers/{tid}/events", headers=headers, json={"kind": kind, **extra})


def test_full_lifecycle_moves_stock_through_transit(client):
    locs, items = ids(client)
    iv = items["IV-001"]
    store0, ward0 = qty_at(client, iv, "STORE"), qty_at(client, iv, "WARD-B")
    t = request(client, locs["STORE"], locs["WARD-B"], iv, 20)
    assert t["status"] == "requested" and t["number"].startswith("TR-")

    assert client.post(f"/transfers/{t['id']}/approve", headers=NURSE).status_code == 403
    r = client.post(f"/transfers/{t['id']}/approve", headers=STORE, json={"note": "ok"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert client.post(f"/transfers/{t['id']}/accept", headers=RUNNER).json()["runner"] == "Ravi"

    r = scan(client, t["id"], "scan_out", code="MM:L:WARD-A")
    assert r.status_code == 409 and "Pick up at Central Store" in r.json()["detail"]
    r = scan(client, t["id"], "scan_out", code="MM:L:STORE", client_event_id="out-1")
    assert r.status_code == 200, r.text
    assert r.json()["transfer"]["status"] == "in_transit"
    assert qty_at(client, iv, "STORE") == store0 - 20
    assert qty_at(client, iv, "IN-TRANSIT") == 20
    assert qty_at(client, iv, "WARD-B") == ward0

    assert scan(client, t["id"], "heartbeat", zone="Level 3 lift").status_code == 200
    r = scan(client, t["id"], "scan_in", code="MM:L:WARD-A")
    assert r.status_code == 409 and "goes to Ward B" in r.json()["detail"]
    r = scan(client, t["id"], "scan_in", code="MM:L:WARD-B", client_event_id="in-1")
    assert r.json()["transfer"]["status"] == "received"
    assert qty_at(client, iv, "IN-TRANSIT") == 0
    assert qty_at(client, iv, "WARD-B") == ward0 + 20

    events = [e["kind"] for e in client.get(f"/transfers/{t['id']}").json()["events"]]
    assert events == ["requested", "approved", "accepted", "scan_out", "heartbeat", "scan_in"]


def test_offline_replay_counts_once_and_keeps_the_phone_time(client):
    locs, items = ids(client)
    sku = items["SY-001"]
    t = request(client, locs["STORE"], locs["WARD-C"], sku, 10)
    client.post(f"/transfers/{t['id']}/approve", headers=STORE)
    approved_long_ago(t["id"], minutes=10)
    scanned_at = (clock.now() - timedelta(minutes=3)).isoformat()  # in the lift, after approval
    store0 = qty_at(client, sku, "STORE")

    first = scan(client, t["id"], "scan_out", client_event_id="lift-1", occurred_at=scanned_at)
    again = scan(client, t["id"], "scan_out", client_event_id="lift-1", occurred_at=scanned_at)
    assert first.status_code == again.status_code == 200
    assert first.json()["duplicate"] is False and again.json()["duplicate"] is True
    assert qty_at(client, sku, "STORE") == store0 - 10  # moved once

    event = next(e for e in client.get(f"/transfers/{t['id']}").json()["events"] if e["kind"] == "scan_out")
    assert datetime.fromisoformat(event["occurred_at"]) == datetime.fromisoformat(scanned_at)
    assert event["synced_late"] is True


def test_a_slow_phone_clock_cannot_put_a_scan_before_approval(client):
    locs, items = ids(client)
    t = request(client, locs["STORE"], locs["WARD-C"], items["SY-001"], 2)
    approved = client.post(f"/transfers/{t['id']}/approve", headers=STORE).json()["decided_at"]
    before = (datetime.fromisoformat(approved) - timedelta(hours=1)).isoformat()
    r = scan(client, t["id"], "scan_out", occurred_at=before)
    assert datetime.fromisoformat(r.json()["transfer"]["scanned_out_at"]) == datetime.fromisoformat(approved)


def approved_long_ago(transfer_id: int, minutes: int) -> None:
    """Pretend the approval happened earlier, so a delayed offline scan can fall after it."""
    from app.db import SessionLocal
    from app.models import Transfer

    with SessionLocal() as s:
        t = s.get(Transfer, transfer_id)
        t.decided_at = clock.now() - timedelta(minutes=minutes)
        s.commit()


def test_quiet_run_is_last_seen_and_a_reporting_late_run_is_delayed(client):
    locs, items = ids(client)
    sku = items["SY-004"]
    long_ago = (clock.now() - timedelta(minutes=20)).isoformat()

    quiet = request(client, locs["STORE"], locs["ICU"], sku, 5)
    client.post(f"/transfers/{quiet['id']}/approve", headers=STORE)
    approved_long_ago(quiet["id"], minutes=30)
    scan(client, quiet["id"], "scan_out", occurred_at=long_ago)
    t = client.get(f"/transfers/{quiet['id']}").json()
    assert t["state"] == "last_seen" and "Not marked missing" in t["state_detail"]

    late = request(client, locs["STORE"], locs["ED"], sku, 5)
    client.post(f"/transfers/{late['id']}/approve", headers=STORE)
    approved_long_ago(late["id"], minutes=30)
    scan(client, late["id"], "scan_out", occurred_at=long_ago)
    scan(client, late["id"], "heartbeat", zone="Corridor, Level 2")
    t = client.get(f"/transfers/{late['id']}").json()
    assert t["state"] == "delayed" and "Expected 10 min" in t["state_detail"]


def test_ward_to_ward_needs_a_supervisor(client):
    locs, items = ids(client)
    t = request(client, locs["WARD-C"], locs["WARD-B"], items["IV-001"], 10)
    r = client.post(f"/transfers/{t['id']}/approve", headers=STORE)
    assert r.status_code == 403 and "supervisor" in r.json()["detail"]
    assert client.post(f"/transfers/{t['id']}/approve", headers=SUPER).status_code == 200


def test_scanning_a_box_takes_that_lot_first(client):
    locs, items = ids(client)
    iv = items["IV-001"]
    c_batches = next(l for l in client.get(f"/items/{iv}").json()["locations"] if l["location_code"] == "WARD-C")["batches"]
    later_lot = c_batches[-1]  # not the earliest expiry
    t = request(client, locs["WARD-C"], locs["WARD-A"], iv, 5)
    client.post(f"/transfers/{t['id']}/approve", headers=SUPER)
    r = scan(client, t["id"], "scan_out", code=f"MM:B:{later_lot['batch_id']}")
    assert r.status_code == 200, r.text
    moves = client.get(f"/movements?item_id={iv}&limit=1").json()
    assert moves[0]["lot_number"] == later_lot["lot_number"] and moves[0]["to"] == "In transit"


def test_reject_needs_a_reason_and_cancel_only_before_leaving(client):
    locs, items = ids(client)
    t = request(client, locs["STORE"], locs["WARD-D"], items["CT-003"], 2)
    assert client.post(f"/transfers/{t['id']}/reject", headers=STORE, json={}).status_code == 409
    r = client.post(f"/transfers/{t['id']}/reject", headers=STORE, json={"note": "Use the ward's stock first"})
    assert r.json()["status"] == "rejected"

    t2 = request(client, locs["STORE"], locs["WARD-D"], items["CT-003"], 2)
    client.post(f"/transfers/{t2['id']}/approve", headers=STORE)
    scan(client, t2["id"], "scan_out")
    r = client.post(f"/transfers/{t2['id']}/cancel", headers=SUPER)
    assert r.status_code == 409 and "haven't left" in r.json()["detail"]


def test_cannot_request_more_than_the_source_has(client):
    locs, items = ids(client)
    r = client.post("/transfers", headers=NURSE, json={
        "from_location_id": locs["WARD-D"], "to_location_id": locs["WARD-B"], "item_id": items["CT-003"], "qty": 5,
    })
    assert r.status_code == 409 and "has only 0 usable" in r.json()["detail"]


def test_screens_are_told_about_changes(client):
    locs, items = ids(client)
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "hello"
        request(client, locs["STORE"], locs["WARD-A"], items["SY-001"], 3)
        msg = ws.receive_json()
        assert msg == {"type": "changed", "path": "/transfers"}


def test_ledger_still_matches_balances(session):
    from test_ledger import test_seed_balances_match_the_ledger

    test_seed_balances_match_the_ledger(session)
