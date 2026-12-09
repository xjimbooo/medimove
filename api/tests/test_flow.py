"""Runs the demo flows through the API against a temporary database."""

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


@pytest.fixture()
def simple(client):
    """The story's exact numbers come from the simple rule."""
    client.post("/forecast-mode", json={"mode": "simple"})
    return client


def ward(snap, wid):
    return next(w for w in snap["wards"] if w["id"] == wid)


def test_full_demo_flow(simple):
    client = simple
    snap = client.get("/dashboard").json()
    assert ward(snap, "ward-b")["health"] == "ok"
    assert snap["recommendation"] is None

    snap = client.post("/demo/spike").json()
    rec = snap["recommendation"]
    assert (rec["from_id"], rec["to_id"], rec["qty"]) == ("ward-c", "ward-b", 32)
    assert ward(snap, "ward-b")["shortfall"] == 24
    assert {a["kind"] for a in snap["alerts"]} == {"shortage", "expiry"}
    assert any("Ward B may run out at 4:00 AM" in m["body"] for m in snap["sms"])

    tid = rec["id"]
    snap = client.post(f"/transfers/{tid}/approve").json()
    assert snap["recommendation"] is None
    assert client.post(f"/transfers/{tid}/approve").status_code == 409
    assert snap["sms"][0]["to_name"] == "Runner Ravi"

    client.post("/demo/advance", json={"minutes": 10})
    snap = client.post("/scans", json={"transfer_id": tid, "kind": "out", "zone": "Ward C"}).json()
    assert snap["transfers"][0]["state"] == "in_transit"

    client.post("/demo/advance", json={"minutes": 4})
    client.post("/demo/heartbeat", json={"transfer_id": tid, "zone": "Level 3 lift"})
    snap = client.post("/demo/advance", json={"minutes": 10}).json()
    t = snap["transfers"][0]
    assert t["state"] == "last_seen"
    assert "Level 3 lift, 11:14 PM" in t["state_detail"]
    # A quiet phone is not a delay alarm.
    assert not any(a["kind"] == "delay" for a in snap["alerts"])
    assert not any("delayed" in m["body"] for m in snap["sms"])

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


def test_ai_forecast_still_flags_ward_b_and_proposes_the_same_move(client):
    snap = client.post("/demo/spike").json()
    assert snap["demo"]["forecast_mode"] == "ai"
    b = ward(snap, "ward-b")
    assert b["shortfall"] > 0
    assert b["forecast_per_hour"] < 8  # the model expects the surge to ease overnight
    rec = snap["recommendation"]
    assert (rec["from_id"], rec["to_id"], rec["qty"]) == ("ward-c", "ward-b", 32)
    assert "forecast expects" in rec["explanation"]
    model = snap["demo"]["model"]
    assert model["model_mae"] < model["simple_mae"]


def test_switching_forecast_changes_the_numbers(client):
    ai = client.post("/demo/spike").json()
    simple = client.post("/forecast-mode", json={"mode": "simple"}).json()
    assert ward(simple, "ward-b")["runs_out_at"] == "2026-12-09T04:00:00"
    assert ward(ai, "ward-b")["runs_out_at"] > ward(simple, "ward-b")["runs_out_at"]
    rows = {r["measure"]: r["before"] for r in simple["impact"]["comparison"]}
    assert rows["Sets short before the 7:00 AM delivery"] == "24"
    # Restart keeps the chosen forecast.
    assert client.post("/demo/reset").json()["demo"]["forecast_mode"] == "simple"


@pytest.mark.parametrize("mode", ["simple", "ai"])
def test_busy_ward_c_is_refused_as_donor(client, mode):
    client.post("/forecast-mode", json={"mode": mode})
    client.post("/demo/spike")
    snap = client.post("/demo/busy", json={"ward_id": "ward-c"}).json()
    old = next(t for t in snap["transfers"] if t["status"] == "withdrawn")
    assert old["from_id"] == "ward-c"
    assert "Ward C can't give" in old["withdrawn_reason"]
    rec = snap["recommendation"]
    assert rec["from_id"] not in ("ward-c", "store")
    assert rec["to_id"] == "ward-b"
    assert any("Ward C can't give" in r for r in rec["ruled_out"])
    assert ward(snap, "ward-c")["shortfall"] == 0  # busy, but not short itself
    assert client.post("/demo/busy", json={"ward_id": "ward-c"}).status_code == 409


@pytest.mark.parametrize("mode", ["simple", "ai"])
def test_busy_ward_a_surge_raises_its_forecast_and_a_shortage(client, mode):
    client.post("/forecast-mode", json={"mode": mode})
    before = ward(client.get("/dashboard").json(), "ward-a")
    snap = client.post("/demo/busy", json={"ward_id": "ward-a"}).json()
    a = ward(snap, "ward-a")
    assert a["runs_out_at"] < before["runs_out_at"]
    assert a["shortfall"] > 0
    assert snap["recommendation"]["to_id"] == "ward-a"


def test_planned_bulk_transfer_is_not_counted_as_demand(simple):
    snap = simple.post("/demo/bulk-transfer").json()
    a = ward(snap, "ward-a")
    assert a["stock"] == 40
    assert a["usage_per_hour"] == 3  # forecast still from Ward A's own use
    assert ward(snap, "theatre")["stock"] == 20
    t = snap["transfers"][0]
    assert (t["kind"], t["state"], t["to_id"]) == ("planned", "planned", "theatre")
    assert "Not counted as demand" in t["state_detail"]
    assert snap["recommendation"] is None
    assert snap["impact"]["governance"]["approved"] == 0
    assert simple.post("/demo/bulk-transfer").status_code == 409


def test_delay_over_15_minutes_alerts_and_sends_sms(simple):
    snap = simple.post("/demo/spike").json()
    tid = snap["recommendation"]["id"]
    assert simple.post("/demo/delay").status_code == 409  # nothing on the way yet
    simple.post(f"/transfers/{tid}/approve")
    simple.post("/scans", json={"transfer_id": tid, "kind": "out", "zone": "Ward C"})
    snap = simple.post("/demo/delay").json()
    assert snap["transfers"][0]["state"] == "delayed"
    assert snap["alerts"][0]["kind"] == "delay"
    delay_sms = [m for m in snap["sms"] if "16 min" in m["body"]]
    assert {m["to_name"] for m in delay_sms} == {"Runner Ravi", "Night supervisor"}
    # Sent once, not again on the next change.
    snap = simple.post("/demo/advance", json={"minutes": 1}).json()
    assert len([m for m in snap["sms"] if "delayed" in m["body"]]) == 1


def test_websocket_sends_snapshot_on_connect_and_change(client):
    with client.websocket_connect("/ws") as ws:
        first = ws.receive_json()
        assert first["type"] == "snapshot"
        client.post("/demo/spike")
        msg = ws.receive_json()
        assert msg["data"]["recommendation"]["qty"] == 32
