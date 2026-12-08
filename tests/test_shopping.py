"""The shopping list, and the waste statistics from the Used up / Tossed history."""
from contextlib import closing
from datetime import date, timedelta

from app import store
from tests.helpers import d


def shop(client):
    return [(i["name"], i["done"]) for i in client.get("/api/shopping").json()]


def test_add_tick_untick_delete(client):
    r = client.post("/api/shopping", json={"name": "  Milk ", "note": "2 L"})
    assert r.status_code == 200 and r.json()["added"] and r.json()["note"] == "2 L"
    mid = r.json()["id"]
    assert client.post("/api/shopping", json={"name": "milk"}).json() == {**client.get("/api/shopping").json()[0], "added": False}
    assert client.post("/api/shopping", json={"name": "Eggs"}).json()["added"]
    assert client.post("/api/shopping", json={"name": "egg"}).json()["added"] is False   # plural doesn't matter
    client.patch(f"/api/shopping/{mid}", json={"done": True})
    assert shop(client) == [("Eggs", False), ("Milk", True)]                            # still to buy first
    client.patch(f"/api/shopping/{mid}", json={"done": False, "name": "Oat milk"})
    assert ("Oat milk", False) in shop(client)
    client.delete(f"/api/shopping/{mid}")
    assert shop(client) == [("Eggs", False)]
    assert client.post("/api/shopping", json={"name": " "}).status_code == 400
    assert client.patch("/api/shopping/999", json={"done": True}).status_code == 404


def test_ticked_items_can_be_cleared(client):
    for n in ("A", "B", "C"):
        client.post("/api/shopping", json={"name": n})
    ids = [i["id"] for i in client.get("/api/shopping").json()]
    client.patch(f"/api/shopping/{ids[0]}", json={"done": True})
    client.patch(f"/api/shopping/{ids[1]}", json={"done": True})
    assert client.post("/api/shopping/clear-done").json() == {"deleted": 2}
    assert shop(client) == [("C", False)]


def test_adding_food_ticks_it_off_the_list(client):
    client.post("/api/shopping", json={"name": "Bananas"})
    client.post("/api/shopping", json={"name": "Bread"})
    r = client.post("/api/food", json={"name": "banana", "shelf_days": 5})
    assert r.json()["ticked"] == ["Bananas"]
    assert shop(client) == [("Bread", False), ("Bananas", True)]


def test_add_many_uses_the_type_you_gave_last_time(client):
    client.post("/api/food", json={"name": "Yogurt", "category": "Dairy", "shelf_days": 10})
    client.post("/api/shopping", json={"name": "Apples"})
    assert client.post("/api/shopping/add-many", json={"names": ["Yogurt", "Apples", "Rice"]}).json() == {"added": 2, "already": 1}
    cats = {i["name"]: i["category"] for i in client.get("/api/shopping").json()}
    assert cats == {"Yogurt": "Dairy", "Apples": "Other", "Rice": "Other"}
    assert client.post("/api/shopping/add-many", json={"names": ["  "]}).status_code == 400


def test_old_ticked_items_drop_off(client):
    client.post("/api/shopping", json={"name": "Old"})
    with closing(store.db()) as c:
        c.execute("UPDATE shopping SET done=1, done_on=?", ((date.today() - timedelta(days=8)).isoformat(),))
        c.commit()
    assert shop(client) == []


# ---------- waste statistics ----------

def finished(client, name, status, days_ago=0, category="Other"):
    fid = client.post("/api/food", json={"name": name, "category": category, "bought_on": d(-days_ago - 5), "shelf_days": 3}).json()["id"]
    client.post(f"/api/food/{fid}/status", json={"status": status})
    with closing(store.db()) as c:
        c.execute("UPDATE foods SET status_on=? WHERE id=?", (d(-days_ago), fid))
        c.commit()


def test_stats_count_used_and_tossed_by_month_type_and_name(client):
    finished(client, "Milk", "used", category="Dairy")
    finished(client, "Milk", "tossed", category="Dairy")
    finished(client, "milk", "tossed", category="Dairy")
    finished(client, "Spinach", "tossed", category="Produce")
    finished(client, "Ancient", "tossed", days_ago=400)                  # older than the months asked for
    client.post("/api/food", json={"name": "Gone off", "bought_on": d(-10), "shelf_days": 2})
    s = client.get("/api/food/stats?months=3").json()
    assert len(s["months"]) == 3 and s["months"][-1]["month"] == date.today().strftime("%Y-%m")
    assert s["months"][-1] == {"month": date.today().strftime("%Y-%m"), "used": 1, "tossed": 3}
    assert (s["used"], s["tossed"], s["waste_pct"], s["expired_now"]) == (1, 3, 75, 1)
    assert s["top_tossed"][0] == {"name": "Milk", "count": 2}
    assert s["by_type"][0] == {"category": "Dairy", "used": 1, "tossed": 2}


def test_stats_with_no_history(client):
    s = client.get("/api/food/stats").json()
    assert (s["used"], s["tossed"], s["waste_pct"], s["top_tossed"]) == (0, 0, None, [])
    assert len(s["months"]) == 6
