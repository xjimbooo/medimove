"""Day 5: the Ward B / Ward C story on real ledger data, the forecast, suggestions and SMS.

The clock is fixed at 11 PM so "before the 07:00 top-up" means the same thing whenever tests run.
"""

from datetime import datetime, timedelta

import pytest

from app import clock

pytestmark = pytest.mark.usefixtures("reseed")

NURSE = {"X-Actor-Role": "nurse", "X-Actor-Name": "Aina"}
SUPER = {"X-Actor-Role": "supervisor", "X-Actor-Name": "Night supervisor"}
RUNNER = {"X-Actor-Role": "runner", "X-Actor-Name": "Ravi"}


@pytest.fixture(autouse=True)
def eleven_pm(monkeypatch):
    real_now = clock.now
    base = real_now().replace(hour=23, minute=0, second=0, microsecond=0)
    started = real_now()
    # Time still moves, from 11 PM today.
    monkeypatch.setattr(clock, "now", lambda: base + (real_now() - started))


def ids(client):
    locs = {l["code"]: l["id"] for l in client.get("/locations").json()}
    items = {i["sku"]: i["id"] for i in client.get("/items").json()}
    return locs, items


def outlook(client, loc, item, method=None):
    q = f"/insights?location_id={loc}" + (f"&method={method}" if method else "")
    return next(r for r in client.get(q).json()["rows"] if r["item_id"] == item)


def suggestion_to(client, loc, item):
    return next((t for t in client.get("/transfers").json()
                 if t["kind"] == "rescue" and t["status"] == "proposed" and t["to_id"] == loc and t["item_id"] == item), None)


def test_model_beats_the_simple_rule_on_held_out_days(client):
    info = client.get("/insights").json()["model"]
    # Scored on 3 two-week windows, each by a model that never saw it.
    assert info["simulated"] is True and info["test_days"] == 42
    # Clearly ahead, not just by luck (5-12% across demo dates on this data).
    assert info["improvement_pct"] >= 3


def test_story_shortage_on_b_expiry_on_c_move_and_delivery(client):
    locs, items = ids(client)
    b, c, iv = locs["WARD-B"], locs["WARD-C"], items["IV-001"]

    # 11 PM: Ward B is fine; Ward C holds IV sets that will expire before it can use them.
    assert outlook(client, b, iv)["shortfall"] == 0
    assert outlook(client, c, iv)["expiring_unused"] >= 25
    assert suggestion_to(client, b, iv) is None

    # A busy evening: 30 IV sets used on Ward B in the last few hours.
    r = client.post("/usage", headers=NURSE, json={"location_id": b, "item_id": iv, "qty": 30})
    assert r.status_code == 201, r.text
    for method in ("ai", "simple"):
        o = outlook(client, b, iv, method)
        assert o["shortfall"] > 0 and o["surge"] > 1, method

    # MediMove suggests moving Ward C's expiring stock, and texts the supervisor.
    t = suggestion_to(client, b, iv)
    assert t is not None
    assert t["from_code"] == "WARD-C" and t["expiry_rescue"] > 0 and t["qty"] >= t["expiry_rescue"]
    assert "would otherwise expire unused" in t["reason"]
    assert "keeps" in t["details"]["donor_check"]
    sms = client.get("/notifications").json()
    assert any(n["to_role"] == "supervisor" and t["number"] in n["body"] for n in sms)

    # The supervisor approves; the runner is texted, moves it; the shortage and the waste are gone.
    assert client.post(f"/transfers/{t['id']}/approve", headers=SUPER).status_code == 200
    assert any(n["to_role"] == "runner" and t["number"] in n["body"] for n in client.get("/notifications").json())
    client.post(f"/transfers/{t['id']}/events", headers=RUNNER, json={"kind": "scan_out", "code": "MM:L:WARD-C"})
    client.post(f"/transfers/{t['id']}/events", headers=RUNNER, json={"kind": "scan_in", "code": "MM:L:WARD-B"})
    assert outlook(client, b, iv)["shortfall"] == 0
    assert outlook(client, c, iv)["expiring_unused"] < 25


def test_a_busy_donor_is_refused_and_the_suggestion_moves(client):
    locs, items = ids(client)
    a, c, sku = locs["WARD-A"], locs["WARD-C"], items["IV-004"]  # 22G cannulas: Ward A short, Ward C could give
    client.post("/usage", headers=NURSE, json={"location_id": a, "item_id": sku, "qty": outlook(client, a, sku)["stock"] - 1})
    first = suggestion_to(client, a, sku)
    assert first is not None
    donor = first["from_code"]

    # The donor ward gets busy: it now needs its stock itself.
    donor_id = locs[donor]
    left = outlook(client, donor_id, sku)["stock"]
    client.post("/usage", headers=SUPER, json={"location_id": donor_id, "item_id": sku, "qty": max(left - 2, 1)})
    gone = client.get(f"/transfers/{first['id']}").json()
    assert gone["status"] == "cancelled" and "Withdrawn by MediMove" in gone["decision_note"]
    second = suggestion_to(client, a, sku)
    assert second is not None and second["from_code"] != donor
    assert any(r.startswith(outlook(client, donor_id, sku)["location_name"]) for r in second["details"]["ruled_out"])


def test_only_a_supervisor_switches_the_forecast(client):
    assert client.post("/settings/forecast-mode", headers=NURSE, json={"mode": "simple"}).status_code == 403
    r = client.post("/settings/forecast-mode", headers=SUPER, json={"mode": "simple"})
    assert r.status_code == 200 and r.json()["mode"] == "simple"
    assert client.get("/insights").json()["method"] == "simple"
    client.post("/settings/forecast-mode", headers=SUPER, json={"mode": "ai"})


def test_ledger_still_matches_balances(session):
    from test_ledger import test_seed_balances_match_the_ledger

    test_seed_balances_match_the_ledger(session)
