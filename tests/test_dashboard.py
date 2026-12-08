"""The home dashboard summary (/api/dashboard) and its own key."""
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient

from app import auth, main


def d(n=0):
    return (date.today() + timedelta(days=n)).isoformat()


def add_event(client, title, start, **kw):
    r = client.post("/api/local-events", json={"title": title, "start": start, **kw})
    assert r.status_code == 200, r.text


def add_food(client, name, days):
    r = client.post("/api/food", json={"name": name, "shelf_days": days})
    assert r.status_code == 200, r.text


def test_next_events_from_now_and_food_closest_to_expiring(client):
    past = (datetime.now() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
    add_event(client, "Already over", past)
    add_event(client, "Dentist", f"{d(3)}T14:30")
    add_event(client, "Trash day", d(1), all_day=True)
    add_event(client, "Far away", f"{d(200)}T10:00")
    add_event(client, "Piano", f"{d(5)}T16:00")
    add_event(client, "Later", f"{d(9)}T16:00")
    for name, days in [("Milk", 4), ("Rice", 300), ("Spinach", 1), ("Eggs", 14), ("Yogurt", 2)]:
        add_food(client, name, days)
    r = client.get("/api/dashboard").json()
    assert [e["title"] for e in r["events"]] == ["Trash day", "Dentist", "Piano"]
    assert r["events"][0]["allDay"] is True
    assert [f["name"] for f in r["food"]] == ["Spinach", "Yogurt", "Milk"]
    assert r["food"][0]["days_left"] == 1
    assert client.get("/api/dashboard?events_n=5&food_n=1").json()["food"] == r["food"][:1]


def test_all_day_event_today_still_counts(client):
    add_event(client, "Birthday", d(0), all_day=True)
    assert [e["title"] for e in client.get("/api/dashboard").json()["events"]] == ["Birthday"]


def test_the_key_opens_only_the_summary(client, monkeypatch):
    monkeypatch.setattr(auth, "DASHBOARD_KEY", "k" * 32)
    assert client.put("/api/auth/password", json={"new": "hunter22"}).status_code == 200
    s = TestClient(main.app)
    assert s.get("/api/dashboard").status_code == 401
    assert s.get("/api/dashboard", headers={"X-Dashboard-Key": "wrong"}).status_code == 401
    ok = {"X-Dashboard-Key": "k" * 32}
    assert s.get("/api/dashboard", headers=ok).status_code == 200
    assert s.get("/api/food", headers=ok).status_code == 401
    assert s.get("/api/settings", headers=ok).status_code == 401
    assert s.post("/api/dashboard", headers=ok).status_code in (401, 405)


def test_no_key_configured_means_no_key_access(client, monkeypatch):
    monkeypatch.setattr(auth, "DASHBOARD_KEY", "")
    assert client.put("/api/auth/password", json={"new": "hunter22"}).status_code == 200
    s = TestClient(main.app)
    assert s.get("/api/dashboard", headers={"X-Dashboard-Key": ""}).status_code == 401


def test_week_has_seven_days_from_monday_with_event_dots(client, add_source):
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    def on(n):   # day n of this week (0 = Monday)
        return (monday + timedelta(days=n)).isoformat()
    add_event(client, "Piano", f"{on(2)}T16:00")
    add_event(client, "Dentist", f"{on(2)}T09:00")
    add_event(client, "Trash day", on(4), all_day=True)
    ics = ("BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:trip\nSUMMARY:Trip\n"
           f"DTSTART;VALUE=DATE:{on(5).replace('-', '')}\nDTEND;VALUE=DATE:{on(7).replace('-', '')}\n"
           "END:VEVENT\nEND:VCALENDAR\n")
    add_source(name="Family", ics=ics, color="#aa3300")
    add_event(client, "Next week", f"{(monday + timedelta(days=8)).isoformat()}T10:00")
    week = client.get("/api/dashboard").json()["week"]
    assert [w["day"] for w in week] == ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    assert week[0]["date"] == monday.isoformat()
    assert [w["count"] for w in week] == [0, 0, 2, 0, 1, 1, 1]   # the trip covers Sat and Sun
    assert len(week[2]["colors"]) == 2 and week[6]["colors"] == ["#aa3300"]
    assert [w["today"] for w in week].count(True) == 1 and week[today.weekday()]["today"]
    # titles for hovering a day: in order, with a time (or "" for all day) and the color behind each dot
    assert [(e["title"], e["time"]) for e in week[2]["events"]] == [("Dentist", "9:00 AM"), ("Piano", "4:00 PM")]
    assert week[4]["events"] == [{"title": "Trash day", "time": "", "color": week[4]["colors"][0], "priority": "normal"}]
    assert week[5]["events"][0]["title"] == "Trip" and week[5]["events"][0]["color"] == "#aa3300"


def test_urgent_first_and_routine_only_fills_spare_spots(client):
    add_event(client, "Plug in the backup drive", d(1), all_day=True, repeat="weekly", priority="low")
    add_event(client, "Dentist", f"{d(3)}T14:30")
    add_event(client, "Rent due", f"{d(10)}T09:00", priority="high")
    add_event(client, "Piano", f"{d(5)}T16:00", priority="normal")
    r = client.get("/api/dashboard").json()
    assert [(e["title"], e["priority"]) for e in r["events"]] == [
        ("Rent due", "high"), ("Dentist", "normal"), ("Piano", "normal")]
    # with room to spare the routine one comes back, last
    titles = [e["title"] for e in client.get("/api/dashboard?events_n=4").json()["events"]]
    assert titles == ["Rent due", "Dentist", "Piano", "Plug in the backup drive"]


def test_week_events_carry_their_priority(client):
    add_event(client, "Rent due", f"{d(0)}T09:00", priority="high")
    today = next(x for x in client.get("/api/dashboard").json()["week"] if x["today"])
    assert today["events"][0]["priority"] == "high"
