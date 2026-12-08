"""Runs the whole demo flow through the API against a temporary database."""

import os
import tempfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch):
    from app import db

    path = os.path.join(tempfile.mkdtemp(), "test.db")
    monkeypatch.setattr(db, "DB_PATH", path)
    from app.main import app

    with TestClient(app) as c:
        c.post("/demo/reset")
        yield c


def ward(snap, wid):
    return next(w for w in snap["wards"] if w["id"] == wid)


def test_full_demo_flow(client):
    snap = client.get("/dashboard").json()
    assert ward(snap, "ward-b")["health"] == "ok"
    assert snap["recommendation"] is None

    snap = client.post("/demo/spike").json()
    rec = snap["recommendation"]
    assert (rec["from_id"], rec["to_id"], rec["qty"]) == ("ward-c", "ward-b", 32)
    assert ward(snap, "ward-b")["shortfall"] == 24
    assert {a["kind"] for a in snap["alerts"]} == {"shortage", "expiry"}

    tid = rec["id"]
    snap = client.post(f"/transfers/{tid}/approve").json()
    assert snap["recommendation"] is None
    assert client.post(f"/transfers/{tid}/approve").status_code == 409

    client.post("/demo/advance", json={"minutes": 10})
    snap = client.post("/scans", json={"transfer_id": tid, "kind": "out", "zone": "Ward C"}).json()
    assert snap["transfers"][0]["state"] == "in_transit"

    client.post("/demo/advance", json={"minutes": 4})
    client.post("/demo/heartbeat", json={"transfer_id": tid, "zone": "Level 3 lift"})
    snap = client.post("/demo/advance", json={"minutes": 10}).json()
    t = snap["transfers"][0]
    assert t["state"] == "last_seen"
    assert "Level 3 lift, 11:14 PM" in t["state_detail"]

    snap = client.post("/scans", json={"transfer_id": tid, "kind": "in", "zone": "Ward B"}).json()
    assert snap["transfers"][0]["state"] == "confirmed"
    b = ward(snap, "ward-b")
    assert b["shortfall"] == 0
    assert b["runs_out_at"] >= "2026-12-09T08:00"
    assert ward(snap, "ward-c")["expiring_unused"] == 0
    imp = snap["impact"]
    assert imp["environmental"]["sets_rescued"] == 32
    assert imp["social"] == {"wards_covered": 4, "wards_total": 4}
    assert imp["governance"] == {"approved": 1, "handovers_scanned": 2, "handovers_expected": 2}
    rows = {r["measure"]: (r["before"], r["after"]) for r in imp["comparison"]}
    assert rows["Ward B stock lasts until"][0] == "4:00 AM"
    assert rows["Sets short before the 7:00 AM delivery"] == ("24", "0")
    assert rows["Sets expected to expire unused"] == ("32", "0")


def test_websocket_sends_snapshot_on_connect_and_change(client):
    with client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["type"] == "snapshot"
        client.post("/demo/spike")
        msg = ws.receive_json()
        assert msg["data"]["recommendation"]["qty"] == 32
