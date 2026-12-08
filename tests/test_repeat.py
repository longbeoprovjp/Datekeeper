"""Repeating events, changing or deleting one time / the following times / all, reminders, and the .ics export."""
from datetime import date, datetime, timedelta

import icalendar
import pytest

from app import events
from tests.helpers import d


def between(client, lo, hi, query=""):
    r = client.get(f"/api/events?start={lo}T00:00:00&end={hi}T00:00:00{query}")
    assert r.status_code == 200, r.text
    return [e for e in r.json() if e["extendedProps"].get("local")]


def starts(client, lo=None, hi=None):
    return [e["start"] for e in between(client, lo or d(0), hi or d(34))]


def weekly(client, **kw):
    body = {"title": "Swim", "start": f"{d(1)}T17:00", "end": f"{d(1)}T18:00", "repeat": "weekly", **kw}
    r = client.post("/api/local-events", json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_a_weekly_event_shows_every_week_with_its_own_id(client):
    eid = weekly(client)
    evs = between(client, d(0), d(34))
    assert [e["start"] for e in evs] == [f"{d(n)}T17:00" for n in (1, 8, 15, 22, 29)]
    assert [e["end"] for e in evs][:2] == [f"{d(1)}T18:00", f"{d(8)}T18:00"]
    assert len({e["id"] for e in evs}) == 5                                  # FullCalendar needs distinct ids
    p = evs[1]["extendedProps"]
    assert (p["localId"], p["repeat"], p["occurrence"], p["seriesStart"]) == (eid, "weekly", d(8), f"{d(1)}T17:00")


def test_repeat_until_and_other_frequencies(client):
    weekly(client, repeat_until=d(15))
    assert starts(client) == [f"{d(n)}T17:00" for n in (1, 8, 15)]
    client.post("/api/local-events", json={"title": "Bins", "start": d(2), "all_day": True, "repeat": "daily", "repeat_until": d(4)})
    bins = [e for e in between(client, d(0), d(10)) if e["title"] == "Bins"]
    assert [e["start"] for e in bins] == [d(2), d(3), d(4)] and all(e["allDay"] for e in bins)


def test_monthly_and_yearly(client):
    first = date.today().replace(day=10) + timedelta(days=40)
    first = first.replace(day=10)
    client.post("/api/local-events", json={"title": "Rent", "start": first.isoformat(), "all_day": True, "repeat": "monthly"})
    client.post("/api/local-events", json={"title": "Bday", "start": first.isoformat(), "all_day": True, "repeat": "yearly"})
    evs = between(client, first.isoformat(), (first + timedelta(days=400)).isoformat())
    rent = [e["start"] for e in evs if e["title"] == "Rent"]
    assert len(rent) == 14 and all(s.endswith("-10") for s in rent)
    assert [e["start"] for e in evs if e["title"] == "Bday"] == [first.isoformat(), first.replace(year=first.year + 1).isoformat()]


@pytest.mark.parametrize("body", [
    {"title": "x", "start": f"{d(1)}T10:00", "repeat": "hourly"},
    {"title": "x", "start": f"{d(5)}T10:00", "repeat": "weekly", "repeat_until": d(1)},     # stops before it starts
    {"title": "x", "start": f"{d(5)}T10:00", "remind": -5},
    {"title": "x", "start": f"{d(5)}T10:00", "remind": 99999},
])
def test_bad_repeats_and_reminders_are_rejected(client, body):
    assert client.post("/api/local-events", json=body).status_code == 400


def test_delete_only_this_time(client):
    eid = weekly(client)
    assert client.delete(f"/api/local-events/{eid}?scope=this&occurrence={d(8)}").status_code == 200
    assert starts(client) == [f"{d(n)}T17:00" for n in (1, 15, 22, 29)]


def test_delete_this_and_following(client):
    eid = weekly(client)
    client.delete(f"/api/local-events/{eid}?scope=following&occurrence={d(15)}")
    assert starts(client) == [f"{d(1)}T17:00", f"{d(8)}T17:00"]
    client.delete(f"/api/local-events/{eid}?scope=following&occurrence={d(1)}")   # from the first time = all of it
    assert starts(client) == []


def test_a_time_must_be_named_for_this_or_following(client):
    eid = weekly(client)
    assert client.delete(f"/api/local-events/{eid}?scope=this").status_code == 400
    assert client.delete(f"/api/local-events/{eid}?scope=sometimes&occurrence={d(1)}").status_code == 400


def test_change_only_this_time(client):
    eid = weekly(client)
    body = {"title": "Swim (late)", "start": f"{d(8)}T19:00", "end": f"{d(8)}T20:00", "repeat": "weekly"}
    r = client.put(f"/api/local-events/{eid}?scope=this&occurrence={d(8)}", json=body)
    assert r.status_code == 200 and r.json()["id"] != eid
    evs = between(client, d(0), d(34))
    assert [(e["title"], e["start"]) for e in evs if e["start"].startswith(d(8))] == [("Swim (late)", f"{d(8)}T19:00")]
    assert next(e for e in evs if e["title"] == "Swim (late)")["extendedProps"]["repeat"] is None   # a one-off now
    assert len(evs) == 5


def test_change_this_and_following(client):
    eid = weekly(client)
    body = {"title": "Swim", "start": f"{d(15)}T07:00", "end": f"{d(15)}T08:00", "repeat": "weekly"}
    client.put(f"/api/local-events/{eid}?scope=following&occurrence={d(15)}", json=body)
    assert starts(client) == [f"{d(1)}T17:00", f"{d(8)}T17:00", f"{d(15)}T07:00", f"{d(22)}T07:00", f"{d(29)}T07:00"]


def test_change_all_from_a_later_time_moves_the_whole_series(client):
    eid = weekly(client)
    client.delete(f"/api/local-events/{eid}?scope=this&occurrence={d(22)}")
    # opened the 8th-day time, moved it a day later and an hour earlier, saved for all
    body = {"title": "Swim", "start": f"{d(9)}T16:00", "end": f"{d(9)}T17:30", "repeat": "weekly"}
    client.put(f"/api/local-events/{eid}?scope=all&occurrence={d(8)}", json=body)
    evs = between(client, d(0), d(35))
    assert [e["start"] for e in evs] == [f"{d(n)}T16:00" for n in (2, 9, 16, 30)]   # the skipped time moved too
    assert evs[0]["end"] == f"{d(2)}T17:30"


def test_turning_repeat_off_keeps_the_time_you_edited(client):
    eid = weekly(client)
    body = {"title": "Swim", "start": f"{d(8)}T17:00", "end": f"{d(8)}T18:00", "repeat": None}
    client.put(f"/api/local-events/{eid}?scope=all&occurrence={d(8)}", json=body)
    assert starts(client) == [f"{d(8)}T17:00"]


def test_bulk_delete_removes_a_whole_series(client):
    eid = weekly(client)
    assert client.post("/api/local-events/delete", json={"ids": [eid]}).json() == {"deleted": 1}
    assert starts(client) == []


def test_search_shows_the_next_time_of_a_repeating_event(client):
    start = (date.today() - timedelta(days=13)).isoformat()
    client.post("/api/local-events", json={"title": "Choir practice", "start": f"{start}T23:59", "repeat": "weekly"})
    (hit,) = client.get("/api/search?q=choir").json()
    assert hit["start"] == f"{d(1)}T23:59"


# ---------- reminders ----------

def fake_now(monkeypatch, when):
    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return when if tz is None else when.astimezone(tz)
    monkeypatch.setattr(events, "datetime", FakeDatetime)


def test_reminders_come_due_and_can_be_dismissed(client, monkeypatch):
    day = date.today() + timedelta(days=3)
    client.post("/api/local-events", json={"title": "Dentist", "start": f"{day}T14:30", "remind": 30})
    client.post("/api/local-events", json={"title": "No reminder", "start": f"{day}T14:30"})
    fake_now(monkeypatch, datetime.fromisoformat(f"{day}T13:59"))
    assert client.get("/api/reminders").json()["items"] == []
    fake_now(monkeypatch, datetime.fromisoformat(f"{day}T14:00"))
    (item,) = client.get("/api/reminders").json()["items"]
    assert item["title"] == "Dentist" and item["key"]
    client.post("/api/reminders/dismiss", json={"keys": [item["key"]]})
    assert client.get("/api/reminders").json()["items"] == []
    fake_now(monkeypatch, datetime.fromisoformat(f"{day}T15:31"))           # long over: no longer shown anyway
    client.post("/api/local-events", json={"title": "Late", "start": f"{day}T14:00", "remind": 0})
    assert client.get("/api/reminders").json()["items"] == []


def test_each_time_of_a_repeating_event_has_its_own_reminder(client, monkeypatch):
    first = date.today() + timedelta(days=1)
    client.post("/api/local-events", json={"title": "Bins out", "start": first.isoformat(), "all_day": True,
                                           "repeat": "weekly", "remind": 12 * 60})   # 21:00 the evening before
    fake_now(monkeypatch, datetime.combine(first + timedelta(days=6), datetime.min.time()).replace(hour=21))
    (item,) = client.get("/api/reminders").json()["items"]
    assert item["start"] == (first + timedelta(days=7)).isoformat()
    client.post("/api/reminders/dismiss", json={"keys": [item["key"]]})
    fake_now(monkeypatch, datetime.combine(first + timedelta(days=13), datetime.min.time()).replace(hour=21, minute=5))
    assert len(client.get("/api/reminders").json()["items"]) == 1        # next week's is new


# ---------- .ics export ----------

def test_export_has_repeats_skips_reminders_and_tags(client):
    eid = weekly(client, tag="Sport", remind=60, repeat_until=d(29))
    client.delete(f"/api/local-events/{eid}?scope=this&occurrence={d(8)}")
    client.post("/api/local-events", json={"title": "Holiday", "start": d(5), "all_day": True})
    r = client.get("/api/export/events.ics?download=true")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "attachment" in r.headers["content-disposition"]
    cal = icalendar.Calendar.from_ical(r.content)
    evs = {str(e["SUMMARY"]): e for e in cal.walk("VEVENT")}
    swim = evs["Swim"]
    assert swim["RRULE"]["FREQ"] == ["WEEKLY"]
    assert swim["EXDATE"].dts[0].dt.date().isoformat() == d(8)
    assert swim.walk("VALARM")[0]["TRIGGER"].dt == -timedelta(hours=1)
    assert "Sport" in swim.to_ical().decode()
    assert evs["Holiday"]["DTSTART"].dt.isoformat() == d(5)


def test_export_link_key_is_secret_and_can_be_reset(client):
    path = client.get("/api/export/link").json()["path"]
    assert "key=" in path and path.split("key=")[1] not in client.get("/api/settings").text
    assert client.post("/api/export/link/reset").json()["path"] != path


# ---------- routine on set days of the week ----------

def _monday(weeks_ahead=1):
    t = date.today()
    return t - timedelta(days=t.weekday()) + timedelta(weeks=weeks_ahead)


def test_a_routine_can_repeat_on_set_weekdays(client):
    mon = _monday()
    sun = mon - timedelta(days=1)   # starts on a day it doesn't happen on: the first time is the Monday
    r = client.post("/api/local-events", json={
        "title": "Work", "start": f"{sun}T09:00", "end": f"{sun}T17:00", "repeat": "weekly",
        "repeat_days": [4, 0, 2, 2], "priority": "low", "repeat_until": (mon + timedelta(days=11)).isoformat()})
    assert r.status_code == 200, r.text
    evs = between(client, sun.isoformat(), (mon + timedelta(days=20)).isoformat())
    want = [mon + timedelta(days=n) for n in (0, 2, 4, 7, 9, 11)]
    assert [e["start"] for e in evs] == [f"{x}T09:00" for x in want]
    assert evs[0]["end"] == f"{mon}T17:00"
    assert evs[0]["extendedProps"]["repeatDays"] == [0, 2, 4]


def test_set_weekdays_are_for_weekly_routines_only(client):
    base = {"title": "School", "start": f"{d(1)}T08:00", "repeat": "weekly", "repeat_days": [0, 1]}
    assert client.post("/api/local-events", json={**base, "priority": "normal"}).status_code == 400
    assert client.post("/api/local-events", json={**base, "priority": "low", "repeat": "daily"}).status_code == 400
    assert client.post("/api/local-events", json={**base, "priority": "low", "repeat_days": [7]}).status_code == 400
    eid = client.post("/api/local-events", json={**base, "priority": "low"}).json()["id"]
    # saved without days again: back to plain weekly
    r = client.put(f"/api/local-events/{eid}", json={**base, "priority": "low", "repeat_days": None})
    assert r.status_code == 200, r.text
    assert between(client, d(0), d(9))[0]["extendedProps"]["repeatDays"] == []


def test_export_has_the_weekdays_and_starts_on_one(client):
    mon = _monday()
    sun = mon - timedelta(days=1)
    client.post("/api/local-events", json={"title": "Work", "start": f"{sun}T09:00", "repeat": "weekly",
                                           "repeat_days": [0, 3], "priority": "low"})
    cal = icalendar.Calendar.from_ical(client.get("/api/export/events.ics").content)
    ev = next(c for c in cal.walk("VEVENT"))
    assert ev["rrule"]["BYDAY"] == ["MO", "TH"]
    assert ev.decoded("dtstart").date() == mon
