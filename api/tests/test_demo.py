"""Day 6: the 3-minute demo through the demo controls, ESG scoreboard and reports."""

from datetime import datetime, timedelta

import pytest

from app import clock

NURSE = {"X-Actor-Role": "nurse", "X-Actor-Name": "Aina"}
SUPER = {"X-Actor-Role": "supervisor", "X-Actor-Name": "Night supervisor"}


@pytest.fixture(scope="module", autouse=True)
def real_clock_after():
    """Demo restarts move the clock on; put it back for the other test modules (which reseed)."""
    yield
    clock.load_offset(timedelta(0))
    from app import seed
    from app.db import SessionLocal

    with SessionLocal() as s:
        seed.run(s)


def suggestion_for(client, to_code, sku="IV-001"):
    return next((t for t in client.get("/transfers").json()
                 if t["kind"] == "rescue" and t["status"] == "proposed" and t["to_code"] == to_code and t["sku"] == sku), None)


def test_only_a_supervisor_runs_the_demo(client):
    assert client.post("/demo/restart", headers=NURSE).status_code == 403


def test_restart_starts_the_night_shift_at_11pm(client):
    state = client.post("/demo/restart", headers=SUPER).json()
    now = datetime.fromisoformat(state["now"])
    assert now.hour == 23 and now.minute == 0 and state["demo_time"] is True
    # Fresh data: nothing moved yet.
    assert [t for t in client.get("/transfers").json() if t["kind"] == "rescue" and t["to_code"] == "WARD-B"] == []


def test_the_three_minute_story(client):
    client.post("/demo/restart", headers=SUPER)

    # 1. Ward B's busy evening.
    assert client.post("/demo/spike", headers=SUPER).json()["used"] == 30
    t = suggestion_for(client, "WARD-B")
    assert t and t["from_code"] == "WARD-C" and t["expiry_rescue"] > 0

    # 2. Ward C gets busy too: the suggestion moves away from it.
    client.post("/demo/busy", headers=SUPER, json={"location_code": "WARD-C"})
    gone = client.get(f"/transfers/{t['id']}").json()
    assert gone["status"] == "cancelled" and "Ward C" in gone["decision_note"]
    t2 = suggestion_for(client, "WARD-B")
    assert t2 and t2["from_code"] != "WARD-C"

    # 3. The supervisor approves; the runner scans out, goes in the lift; it runs late.
    assert client.post(f"/transfers/{t2['id']}/approve", headers=SUPER).status_code == 200
    assert client.post("/demo/runner", headers=SUPER, json={"transfer_id": t2["id"], "step": "scan_out"}).json()["status"] == "in_transit"
    client.post("/demo/runner", headers=SUPER, json={"transfer_id": t2["id"], "step": "lift"})
    late = client.post("/demo/delay", headers=SUPER, json={"transfer_id": t2["id"]}).json()
    assert late["state"] == "delayed"
    sms = client.get("/notifications").json()
    assert any("delayed" in n["body"] and n["to_role"] == "supervisor" for n in sms)

    # 4. Delivered: Ward B is covered, and the scoreboard counts it.
    done = client.post("/demo/runner", headers=SUPER, json={"transfer_id": t2["id"], "step": "scan_in"}).json()
    assert done["status"] == "received"
    esg = client.get("/esg").json()
    assert esg["social"]["shortages_avoided"] == 1
    assert esg["governance"]["ledger_mismatches"] == 0
    assert esg["governance"]["handovers_scanned"] >= 2


def test_rescue_from_expiry_shows_on_the_scoreboard(client):
    client.post("/demo/restart", headers=SUPER)
    client.post("/demo/spike", headers=SUPER)
    t = suggestion_for(client, "WARD-B")
    client.post(f"/transfers/{t['id']}/approve", headers=SUPER)
    client.post("/demo/runner", headers=SUPER, json={"transfer_id": t["id"], "step": "scan_out"})
    client.post("/demo/runner", headers=SUPER, json={"transfer_id": t["id"], "step": "scan_in"})
    env = client.get("/esg").json()["environmental"]
    assert env["rescued_units"] == t["expiry_rescue"] > 0 and env["rescued_value_rm"] > 0


def test_clock_only_moves_forward(client):
    before = datetime.fromisoformat(client.get("/demo").json()["now"])
    after = datetime.fromisoformat(client.post("/demo/advance", headers=SUPER, json={"minutes": 10}).json()["now"])
    assert timedelta(minutes=9) < after - before < timedelta(minutes=11)
    with pytest.raises(ValueError):
        clock.set_offset(clock.offset() - timedelta(minutes=1))


@pytest.mark.parametrize("name", ["stock-value", "usage", "waste", "transfers"])
def test_reports_as_json_and_csv(client, name):
    rows = client.get(f"/reports/{name}").json()
    assert isinstance(rows, list)
    r = client.get(f"/reports/{name}.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    if rows:
        assert r.text.splitlines()[0].split(",") == list(rows[0].keys())


def test_unknown_report(client):
    assert client.get("/reports/nope").status_code == 404


def iv_at(client, code):
    return sum(r["qty"] for r in client.get("/stock").json() if r["location_code"] == code and r["sku"] == "IV-001")


def test_drip_set_change_takes_one_set_once(client):
    loc = next(l for l in client.get("/locations").json() if l["code"] == "WARD-B")
    before = iv_at(client, "WARD-B")
    story = client.get("/demo").json()["story_id"]
    body = {"location_id": loc["id"], "bed": "03", "key": "test-B-03-1", "story_id": story}
    first = client.post("/drip/change", headers=NURSE, json=body).json()
    again = client.post("/drip/change", headers=NURSE, json=body).json()  # the screen retried
    assert first["new"] is True and again["new"] is False and again["movement_id"] == first["movement_id"]
    assert iv_at(client, "WARD-B") == before - 1
    assert client.get("/esg").json()["governance"]["ledger_mismatches"] == 0


def test_drip_set_change_needs_a_clinical_role(client):
    loc = next(l for l in client.get("/locations").json() if l["code"] == "WARD-B")
    store = {"X-Actor-Role": "storekeeper", "X-Actor-Name": "Store"}
    story = client.get("/demo").json()["story_id"]
    r = client.post("/drip/change", headers=store, json={"location_id": loc["id"], "bed": "01", "key": "test-B-01-1", "story_id": story})
    assert r.status_code == 403


def test_restart_gives_a_new_story_id_and_old_screens_cannot_take_stock(client):
    first = client.post("/demo/restart", headers=SUPER).json()["story_id"]
    second = client.post("/demo/restart", headers=SUPER).json()["story_id"]
    assert first != second and client.get("/demo").json()["story_id"] == second
    # A screen still simulating the previous story can't take a drip set from the new one.
    loc = next(l for l in client.get("/locations").json() if l["code"] == "WARD-B")
    before = iv_at(client, "WARD-B")
    r = client.post("/drip/change", headers=NURSE, json={"location_id": loc["id"], "bed": "02", "key": "old-B-02-0", "story_id": first})
    assert r.status_code == 409 and iv_at(client, "WARD-B") == before


def test_two_screens_sending_the_same_change_at_once_take_one_set(client):
    """Two dashboards open: both send the same drip-set change at the same moment."""
    from concurrent.futures import ThreadPoolExecutor

    loc = next(l for l in client.get("/locations").json() if l["code"] == "WARD-A")
    story = client.get("/demo").json()["story_id"]
    before = iv_at(client, "WARD-A")
    body = {"location_id": loc["id"], "bed": "01", "key": "twin-A-01-0", "story_id": story}
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: client.post("/drip/change", headers=NURSE, json=body).json(), range(4)))
    assert sum(r["new"] for r in results) == 1 and len({r["movement_id"] for r in results}) == 1
    assert iv_at(client, "WARD-A") == before - 1


def qty_at(client, code, sku):
    return sum(r["qty"] for r in client.get("/stock").json() if r["location_code"] == code and r["sku"] == sku)


def test_drip_change_takes_one_set_and_one_bag(client):
    loc = next(l for l in client.get("/locations").json() if l["code"] == "WARD-B")
    story = client.get("/demo").json()["story_id"]
    sets, bags = iv_at(client, "WARD-B"), qty_at(client, "WARD-B", "FL-002")
    body = {"location_id": loc["id"], "bed": "04", "key": "bag-B-04-0", "story_id": story, "fluid_sku": "FL-002"}
    assert client.post("/drip/change", headers=NURSE, json=body).json()["new"] is True
    assert iv_at(client, "WARD-B") == sets - 1 and qty_at(client, "WARD-B", "FL-002") == bags - 1
    # The screen retried: nothing more is taken.
    assert client.post("/drip/change", headers=NURSE, json=body).json()["new"] is False
    assert iv_at(client, "WARD-B") == sets - 1 and qty_at(client, "WARD-B", "FL-002") == bags - 1


def test_drip_change_is_both_or_neither(client):
    """The theatre keeps no Dextrose 5%: the change fails and the drip set isn't taken either."""
    loc = next(l for l in client.get("/locations").json() if l["code"] == "OT")
    story = client.get("/demo").json()["story_id"]
    sets = iv_at(client, "OT")
    body = {"location_id": loc["id"], "bed": "01", "key": "bag-OT-01-0", "story_id": story, "fluid_sku": "FL-004"}
    assert client.post("/drip/change", headers=NURSE, json=body).status_code == 409
    assert iv_at(client, "OT") == sets


def test_drip_change_only_takes_iv_fluid_as_the_bag(client):
    loc = next(l for l in client.get("/locations").json() if l["code"] == "WARD-A")
    story = client.get("/demo").json()["story_id"]
    body = {"location_id": loc["id"], "bed": "02", "key": "bag-A-02-0", "story_id": story, "fluid_sku": "IV-002"}
    assert client.post("/drip/change", headers=NURSE, json=body).status_code == 409


def test_planned_bulk_transfer_is_moved_not_counted_as_demand(client):
    client.post("/demo/restart", headers=SUPER)
    def forecast_a():
        return next(r for r in client.get("/insights").json()["rows"] if r["sku"] == "IV-001" and r["location_name"].startswith("Ward A"))
    before = forecast_a()["daily_rate"]
    t = client.post("/demo/planned", headers=SUPER).json()
    assert t["kind"] == "planned" and t["status"] == "approved" and t["to_code"] == "OT" and t["qty"] == 20
    client.post("/demo/runner", headers=SUPER, json={"transfer_id": t["id"], "step": "scan_out"})
    client.post("/demo/runner", headers=SUPER, json={"transfer_id": t["id"], "step": "scan_in"})
    # Ward A sent 20 sets, but its expected use is unchanged: a move is not demand.
    assert forecast_a()["daily_rate"] == before
    assert client.get("/esg").json()["governance"]["ledger_mismatches"] == 0
