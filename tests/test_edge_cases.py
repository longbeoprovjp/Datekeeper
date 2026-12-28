import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app import events, feeds, settings, store


@pytest.fixture()
def chicago(monkeypatch):
    monkeypatch.setenv("TZ", "America/Chicago")
    time.tzset()
    try:
        yield
    finally:
        monkeypatch.undo()
        time.tzset()


def test_two_devices_can_skip_different_days_at_once(client):
    days = [(date.today() + timedelta(days=i)).isoformat() for i in range(3)]

    def skip(event_id, day, barrier):
        barrier.wait(timeout=10)
        events.delete_local_event(event_id, scope="this", occurrence=day)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(20):
            body = {"title": "Daily", "start": days[0], "all_day": True, "repeat": "daily"}
            event_id = client.post("/api/local-events", json=body).json()["id"]
            barrier = threading.Barrier(2)
            for f in [pool.submit(skip, event_id, day, barrier) for day in days[1:]]:
                f.result()
            with closing(store.db()) as c:
                assert json.loads(c.execute("SELECT skip FROM local_events WHERE id=?", (event_id,)).fetchone()[0]) == days[1:]


def test_occurrence_after_series_ended(client):
    first = date.today()
    row = {"repeat": "daily", "start": first.isoformat(),
           "repeat_until": (first + timedelta(days=2)).isoformat()}
    for scope in ("this", "following"):
        with pytest.raises(HTTPException) as exc:
            events._scope(row, scope, (first + timedelta(days=3)).isoformat())
        assert exc.value.status_code == 400
        assert exc.value.detail == "That's after the event ended"


def test_mixed_time_zones(client):
    ev = events.LocalEventIn(title="Meeting", start="2026-01-01T10:00:00+00:00",
                             end="2026-01-01T11:00:00", all_day=False)
    with pytest.raises(HTTPException) as exc:
        events._check_local(ev)
    assert exc.value.status_code == 400
    assert exc.value.detail == "Bad date/time"


def test_canvas_keeps_unreadable_course(add_source, monkeypatch):
    base = "https://example.test"
    source_id = add_source(kind="canvas", url=base)
    second = False

    async def fake(client, base, path, params):
        if path == "/api/v1/courses":
            return [{"id": 1}, {"id": 10}]
        if path == "/api/v1/courses/1/assignments":
            if second:
                raise RuntimeError("unavailable")
            return [{"id": 7, "name": "Keep", "due_at": "2026-01-01T12:00:00Z"}]
        assert path == "/api/v1/courses/10/assignments"
        return [{"id": 9 if second else 8, "name": "Replace", "due_at": "2026-01-02T12:00:00Z"}]

    monkeypatch.setattr(feeds, "_canvas_get_all", fake)
    asyncio.run(feeds.sync_canvas(source_id, base, "test"))
    second = True
    asyncio.run(feeds.sync_canvas(source_id, base, "test"))
    with closing(store.db()) as c:
        row = c.execute("SELECT items,last_error FROM sources WHERE id=?", (source_id,)).fetchone()
    assert row["last_error"] == "1 course(s) could not be read"
    assert sorted(it["id"] for it in json.loads(row["items"])) == ["1-7", "10-9"]


def test_evening_assignment_counts_on_its_local_day(client, chicago, add_source):
    monday = date.today() - timedelta(days=date.today().weekday())
    evening = datetime.combine(monday, datetime.min.time()).replace(hour=20)   # already Tuesday in UTC
    due = evening.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    add_source("Canvas", kind="canvas", items=[{"id": "1-1", "title": "HW", "due": due, "description": "", "url": ""}])
    week = client.get("/api/dashboard").json()["week"]
    assert [(d["day"], e["time"]) for d in week for e in d["events"] if e["title"] == "HW"] == [("Mon", "8:00 PM")]


def test_dashboard_can_ask_for_no_events(client):
    start = (datetime.now() + timedelta(days=1)).isoformat(timespec="minutes")
    client.post("/api/local-events", json={"title": "Urgent", "start": start, "priority": "high"})
    assert len(client.get("/api/dashboard?events_n=1").json()["events"]) == 1
    assert client.get("/api/dashboard?events_n=0").json()["events"] == []


def test_rejected_settings_change_nothing(client):
    store.set_setting("accent", "#123456")
    before = store.public_settings()
    with pytest.raises(HTTPException) as exc:
        settings.update_settings(settings.SettingsIn(accent="#abcdef", food_alarm_time="25:00"))
    assert exc.value.status_code == 400
    assert exc.value.detail == "alarm time must look like 06:00"
    assert store.public_settings() == before


def test_opening_opened_food_keeps_its_first_date(client):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    with closing(store.db()) as c:
        food_id = c.execute(
            "INSERT INTO foods (name,bought_on,expires_on,shelf_days,open_days,opened_on,created_at) VALUES ('Milk',?,?,10,5,?,?)",
            (yesterday, (date.today() + timedelta(days=9)).isoformat(), yesterday, yesterday)).lastrowid
        c.commit()

    def opened_on():
        with closing(store.db()) as c:
            return c.execute("SELECT opened_on FROM foods WHERE id=?", (food_id,)).fetchone()[0]

    assert client.post(f"/api/food/{food_id}/open", json={"opened": True}).status_code == 200
    assert opened_on() == yesterday
    client.post(f"/api/food/{food_id}/open", json={"opened": False})
    assert opened_on() is None
