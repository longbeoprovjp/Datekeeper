"""All-day events over several days, and two people editing the same repeating event."""
from datetime import date, timedelta

import icalendar

from tests.helpers import d


def add(client, **kw):
    r = client.post("/api/local-events", json={"title": "Winter break", "all_day": True, **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def shown(client, lo=-30, hi=90):
    return client.get("/api/events", params={"start": d(lo), "end": d(hi)}).json()


def test_an_all_day_event_keeps_its_last_day(client):
    eid = add(client, start=d(-3), end=d(7))
    (ev,) = shown(client)
    assert (ev["allDay"], ev["start"], ev["end"]) == (True, d(-3), d(7))
    assert [e["title"] for e in shown(client, 2, 4)] == ["Winter break"]   # a range in the middle of it
    cal = icalendar.Calendar.from_ical(client.get("/api/export/events.ics", params={"download": True}).content)
    (item,) = cal.walk("VEVENT")
    assert (item.decoded("dtstart").isoformat(), item.decoded("dtend").isoformat()) == (d(-3), d(7))
    # back to one day
    assert client.put(f"/api/local-events/{eid}", json={"title": "Winter break", "all_day": True, "start": d(1)}).status_code == 200
    assert shown(client)[0]["end"] is None


def test_an_end_on_the_same_or_the_next_day_is_one_day(client):
    add(client, start=d(1), end=d(1))
    add(client, start=d(3), end=d(4))
    assert [e["end"] for e in shown(client)] == [None, None]
    r = client.post("/api/local-events", json={"title": "x", "all_day": True, "start": d(3), "end": d(2)})
    assert r.status_code == 400


def test_a_repeating_all_day_event_keeps_its_length(client):
    eid = add(client, start=d(0), end=d(3), repeat="weekly", repeat_until=d(8))
    assert [(e["start"], e["end"]) for e in shown(client)] == [(d(0), d(3)), (d(7), d(10))]
    body = {"title": "Trip", "all_day": True, "start": d(8), "end": d(12), "repeat": "weekly", "repeat_until": d(9)}
    assert client.put(f"/api/local-events/{eid}?scope=all&occurrence={d(7)}", json=body).status_code == 200
    assert [(e["start"], e["end"]) for e in shown(client)] == [(d(1), d(5)), (d(8), d(12))]


def test_the_home_dashboard_shows_it_until_its_last_day(client):
    add(client, start=d(-3), end=d(1), priority="high")
    assert [(e["title"], e["start"]) for e in client.get("/api/dashboard").json()["events"]] == [("Winter break", d(0))]


def test_changing_one_time_twice_makes_one_event(client):
    eid = client.post("/api/local-events", json={"title": "Swim", "start": f"{d(1)}T10:00", "repeat": "weekly", "repeat_until": d(20)}).json()["id"]
    url = f"/api/local-events/{eid}?scope=this&occurrence={d(8)}"
    assert client.put(url, json={"title": "Swim early", "start": f"{d(8)}T08:00"}).status_code == 200
    assert client.put(url, json={"title": "Swim late", "start": f"{d(8)}T18:00"}).status_code == 409
    assert sorted(e["title"] for e in shown(client)) == ["Swim", "Swim", "Swim early"]


def test_moving_a_routine_to_a_day_it_does_not_repeat_on_is_refused(client):
    monday = date.today() + timedelta(days=(7 - date.today().weekday()) % 7 + 7)
    body = {"title": "Work", "start": f"{monday}T09:00", "repeat": "weekly", "priority": "low", "repeat_days": [0]}
    eid = client.post("/api/local-events", json=body).json()["id"]
    day = monday + timedelta(days=7)
    url = f"/api/local-events/{eid}?scope=following&occurrence={day}"
    tuesday = f"{day + timedelta(days=1)}T09:00"
    r = client.put(url, json={**body, "start": tuesday})
    assert r.status_code == 400 and "Tuesday" in r.json()["detail"]
    assert client.put(url, json={**body, "start": tuesday, "repeat_days": [1]}).status_code == 200
    assert client.put(url.replace(f"/{eid}?", f"/{eid + 1}?").replace(str(day), tuesday[:10]), json={**body, "start": f"{day + timedelta(days=1)}T11:00", "repeat_days": [1]}).status_code == 200
