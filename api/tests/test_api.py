def find(rows, **match):
    return next(r for r in rows if all(r[k] == v for k, v in match.items()))


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_summary_shows_every_status_from_the_seed(client):
    s = client.get("/summary").json()
    assert s["items"] == 35
    assert s["locations"] == 8
    for status in ("out", "expired", "low", "expiring", "good"):
        assert s["status_counts"][status] > 0, status
    assert s["stock_value_rm"] > 0 and s["expired_value_rm"] > 0


def test_stock_statuses_for_the_seeded_scenarios(client):
    rows = client.get("/stock").json()
    assert find(rows, location_code="WARD-D", sku="CT-003")["status"] == "out"
    assert find(rows, location_code="ED", sku="PPE-005")["status"] == "low"
    expired = find(rows, location_code="WARD-A", sku="WC-001")
    assert expired["status"] == "expired" and expired["expired_qty"] > 0
    assert find(rows, location_code="OT", sku="PPE-003")["status"] == "expiring"


def test_story_ward_c_holds_iv_sets_that_will_expire(client):
    iv = find(client.get("/items", params={"q": "IV administration"}).json(), sku="IV-001")
    item = client.get(f"/items/{iv['id']}").json()
    c = find(item["locations"], location_code="WARD-C")
    assert c["qty"] == 120
    assert c["qty"] > c["max_qty"]
    assert c["batches"][0]["days_to_expiry"] == 14 and c["batches"][0]["qty"] == 60
    assert c["status"] == "expiring"


def test_stock_filters(client):
    locations = client.get("/locations").json()
    ward_b = find(locations, code="WARD-B")
    rows = client.get("/stock", params={"location_id": ward_b["id"]}).json()
    assert rows and all(r["location_code"] == "WARD-B" for r in rows)
    out = client.get("/stock", params={"status": "out"}).json()
    assert out and all(r["status"] == "out" for r in out)


def test_movements_ledger(client):
    moves = client.get("/movements", params={"limit": 5}).json()
    assert len(moves) == 5
    assert moves[0]["kind"] == "opening" and "MediMove" in moves[0]["actor"]
