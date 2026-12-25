from datetime import datetime

import pytest

from app import food
from tests.helpers import d


def add(client, **kw):
    body = {"name": "Item", "bought_on": d(0), "shelf_days": 10, **kw}
    r = client.post("/api/food", json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def get(client, food_id):
    return client.get(f"/api/food/{food_id}").json()


def names(client, query=""):
    return [x["name"] for x in client.get("/api/food" + query).json()]


# ---------- validation ----------

@pytest.mark.parametrize(
    "body",
    [
        {"name": "x"},                                                            # neither a date nor a duration
        {"name": "  ", "shelf_days": 3},                                          # blank name
        {"name": "x", "bought_on": d(0), "expires_on": d(-1)},                    # expires before it was bought
        {"name": "x", "shelf_days": 3, "place": "Garage"},                        # not Fridge / Freezer / Pantry
        {"name": "x", "shelf_days": 3, "member_id": 9999},                        # unknown owner
        {"name": "x", "shelf_days": 99999},                                       # absurd duration
        {"name": "x", "shelf_days": 3, "open_days": 0},                           # after-opening limit must be >= 1
        {"name": "x", "expires_on": "not-a-date"},
    ],
)
def test_invalid_food_is_rejected(client, body):
    assert client.post("/api/food", json=body).status_code == 400


# ---------- the two ways to give a duration ----------

def test_days_work_out_the_date_and_date_works_out_the_days(client):
    by_days = get(client, add(client, bought_on=d(-6), shelf_days=7))
    assert by_days["expires_on"] == d(1)
    by_date = get(client, add(client, bought_on=d(-5), shelf_days=None, expires_on=d(1)))
    assert by_date["shelf_days"] == 6


def test_when_both_are_given_the_date_wins(client):
    item = get(client, add(client, shelf_days=99, expires_on=d(10)))
    assert (item["expires_on"], item["shelf_days"]) == (d(10), 10)


# ---------- "use soon" = 20% or less of the intended time left ----------

@pytest.mark.parametrize(
    "bought, days, state, left",
    [
        (-8, 10, "soon", 2),      # 20% of 10 days is 2 days: exactly on the line counts
        (-7, 10, "fresh", 3),
        (-3, 3, "soon", 0),       # expires today is still usable
        (-10, 7, "expired", -3),
        (0, 28, "fresh", 28),
    ],
)
def test_states(client, bought, days, state, left):
    item = get(client, add(client, bought_on=d(bought), shelf_days=days))
    assert (item["state"], item["days_left"]) == (state, left)


def test_threshold_percent_is_a_setting(client):
    fid = add(client, bought_on=d(-7), shelf_days=10)     # 3 of 10 days left = 30%
    assert get(client, fid)["state"] == "fresh"
    client.put("/api/settings", json={"food_alarm_pct": 30})
    assert get(client, fid)["state"] == "soon"


# ---------- opening ----------

def test_opening_switches_to_the_shorter_limit(client):
    fid = add(client, bought_on=d(0), shelf_days=30, open_days=5)
    assert client.post(f"/api/food/{fid}/open", json={"opened": True}).status_code == 200
    item = get(client, fid)
    assert (item["opened_on"], item["basis"], item["total_days"], item["days_left"]) == (d(0), "opened", 5, 5)
    client.post(f"/api/food/{fid}/open", json={"opened": False})
    item = get(client, fid)
    assert (item["opened_on"], item["basis"], item["days_left"]) == (None, "date", 30)


def test_opening_never_extends_life(client):
    fid = add(client, bought_on=d(-6), shelf_days=7, open_days=5)    # expires tomorrow
    client.post(f"/api/food/{fid}/open", json={"opened": True})
    item = get(client, fid)
    assert (item["basis"], item["days_left"]) == ("date", 1)


def test_cannot_mark_opened_without_an_after_opening_limit(client):
    assert client.post(f"/api/food/{add(client)}/open", json={"opened": True}).status_code == 400


# ---------- list, order, filters ----------

def test_list_is_ordered_by_urgency_and_filters_work(client):
    add(client, name="Old yogurt", category="Dairy", bought_on=d(-10), shelf_days=7)
    add(client, name="Bread", category="Bakery", place="Pantry", bought_on=d(-5), expires_on=d(1))
    add(client, name="Rice", category="Pantry", place="Pantry", shelf_days=365)
    add(client, name="Peas", category="Frozen", place="Freezer", shelf_days=200)
    assert names(client) == ["Old yogurt", "Bread", "Peas", "Rice"]
    assert names(client, "?category=bakery") == ["Bread"]            # case-insensitive
    assert names(client, "?place=Freezer") == ["Peas"]
    assert names(client, "?status=expired") == ["Old yogurt"]
    assert names(client, "?status=soon") == ["Bread"]
    assert names(client, "?status=fresh") == ["Peas", "Rice"]


def test_search_matches_word_starts_not_the_middle(client):
    add(client, name="Old yogurt", category="Dairy")
    add(client, name="Rice", category="Pantry")
    assert names(client, "?q=yog") == ["Old yogurt"]
    assert names(client, "?q=gurt") == []
    assert names(client, "?q=dair&by=category") == ["Old yogurt"]


def test_used_and_tossed_leave_the_active_list_and_can_be_restored(client):
    a, b = add(client, name="A"), add(client, name="B")
    client.post(f"/api/food/{a}/status", json={"status": "used"})
    client.post(f"/api/food/{b}/status", json={"status": "tossed"})
    assert names(client) == []
    assert names(client, "?status=used") == ["A"] and names(client, "?status=tossed") == ["B"]
    assert sorted(names(client, "?status=all")) == ["A", "B"]
    client.post(f"/api/food/{a}/status", json={"status": "active"})
    assert names(client) == ["A"]
    assert client.post(f"/api/food/{a}/status", json={"status": "eaten"}).status_code == 400


def test_delete_and_missing(client):
    fid = add(client)
    assert client.delete(f"/api/food/{fid}").status_code == 200
    assert client.get(f"/api/food/{fid}").status_code == 404
    assert client.put(f"/api/food/{fid}", json={"name": "x", "shelf_days": 3}).status_code == 404


# ---------- owners ----------

def test_food_is_for_everyone_unless_given_an_owner(client, member):
    am, bu = member("Am"), member("Bussy")
    add(client, name="Shared")
    add(client, name="Ams", member_id=am)
    assert get(client, add(client, name="Shared2"))["member_id"] is None
    assert sorted(names(client, f"?member={am}")) == ["Ams", "Shared", "Shared2"]
    assert sorted(names(client, f"?member={bu}")) == ["Shared", "Shared2"]


def test_deleting_a_person_moves_their_food_to_everyone(client, member):
    am = member("Am")
    fid = add(client, member_id=am)
    client.delete(f"/api/members/{am}")
    assert get(client, fid)["member_id"] is None


# ---------- remembered durations and types ----------

def test_suggestions_remember_the_last_values_for_a_food_then_its_type(client):
    add(client, name="Whole milk", category="Dairy", shelf_days=7, open_days=5)
    by_name = client.get("/api/food/suggest?name=whole%20milk").json()
    assert (by_name["from"], by_name["shelf_days"], by_name["open_days"]) == ("name", 7, 5)
    add(client, name="Cheese", category="Dairy", shelf_days=21)
    by_type = client.get("/api/food/suggest?name=never-seen&category=Dairy").json()
    assert (by_type["from"], by_type["shelf_days"]) == ("type", 21)
    assert client.get("/api/food/suggest?name=nothing").json() == {}


def test_types(client):
    assert client.get("/api/food/types").json()[:3] == ["Produce", "Dairy", "Meat & fish"]
    add(client, name="Cumin", category="Spices")
    add(client, name="Paprika", category="spices")                     # same type, different capitals
    types = client.get("/api/food/types").json()
    assert types.count("Spices") == 1 and "spices" not in types


# ---------- expiry calendar ----------

def test_expiry_events_only_for_active_food_inside_the_range(client):
    soon, gone = add(client, name="Milk", shelf_days=3), add(client, name="Gone", shelf_days=3)
    add(client, name="Far", shelf_days=200)
    client.post(f"/api/food/{gone}/status", json={"status": "used"})
    ev = client.get(f"/api/food/events?start={d(-1)}T00:00:00Z&end={d(10)}T00:00:00Z").json()
    assert [e["title"] for e in ev] == ["Expires: Milk"]
    assert ev[0]["start"] == d(3) and ev[0]["extendedProps"]["foodId"] == soon


# ---------- morning alarm ----------

def test_alarm_lists_only_food_that_is_running_low(client):
    add(client, name="Expired", bought_on=d(-10), shelf_days=7)
    add(client, name="Low", bought_on=d(-8), shelf_days=10)
    add(client, name="Fine", shelf_days=30)
    used = add(client, name="Eaten", bought_on=d(-10), shelf_days=7)
    client.post(f"/api/food/{used}/status", json={"status": "used"})
    alarm = client.get("/api/food/alarm").json()
    assert [i["name"] for i in alarm["items"]] == ["Expired", "Low"]
    assert alarm["pct"] == 20 and alarm["enabled"] is True


def test_alarm_dismissal_is_remembered_for_today(client):
    assert client.get("/api/food/alarm").json()["dismissed"] is False
    client.post("/api/food/alarm/dismiss")
    assert client.get("/api/food/alarm").json()["dismissed"] is True


def test_alarm_only_fires_after_its_time(client, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 11, 7, 5, 59)

    monkeypatch.setattr(food, "datetime", Clock)
    assert client.get("/api/food/alarm").json()["fired"] is False       # 05:59, alarm at 06:00
    client.put("/api/settings", json={"food_alarm_time": "05:59"})
    assert client.get("/api/food/alarm").json()["fired"] is True


def test_alarm_settings_are_validated(client):
    assert client.put("/api/settings", json={"food_alarm_time": "25:99"}).status_code == 400
    assert client.put("/api/settings", json={"food_alarm_pct": 500}).json()["food_alarm_pct"] == "50"   # clamped
    assert client.put("/api/settings", json={"food_alarm_pct": 1}).json()["food_alarm_pct"] == "5"


# ---------- several at once ----------

def test_bulk_used_tossed_restore_and_delete(client):
    a, b, c, _keep = add(client, name="A"), add(client, name="B"), add(client, name="C"), add(client, name="Keep")
    r = client.post("/api/food/bulk", json={"ids": [a, b, b, 99999], "action": "used"})
    assert r.status_code == 200 and r.json() == {"changed": 2}
    assert get(client, a)["status"] == "used" and get(client, a)["status_on"] == d(0)
    assert sorted(names(client)) == ["C", "Keep"]
    client.post("/api/food/bulk", json={"ids": [c], "action": "tossed"})
    assert get(client, c)["status"] == "tossed"
    client.post("/api/food/bulk", json={"ids": [a, c], "action": "active"})
    assert get(client, a)["status"] == "active" and get(client, a)["status_on"] is None
    r = client.post("/api/food/bulk", json={"ids": [a, b, c], "action": "delete"})
    assert r.json() == {"changed": 3} and names(client) == ["Keep"]
    assert client.get(f"/api/food/{a}").status_code == 404


@pytest.mark.parametrize("body", [
    {"ids": [], "action": "used"}, {"ids": list(range(1001)), "action": "used"},
    {"ids": [1], "action": "eaten"}, {"ids": [1]}, {"action": "used"},
])
def test_bulk_rejects_bad_requests(client, body):
    assert client.post("/api/food/bulk", json=body).status_code in (400, 422)
