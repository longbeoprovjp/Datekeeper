"""The bell: which Canvas assignments count as new."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone

from app import news, store


def item(i, days=3, title=None):
    due = (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"id": str(i), "title": title or f"HW {i}", "due": due, "description": "Course\nNot submitted", "url": ""}


def sync(sid, items, complete=True):
    """What sync_canvas does once Canvas has answered."""
    with closing(store.db()) as c:
        c.execute("UPDATE sources SET items=? WHERE id=?", (json.dumps(items), sid))
        c.commit()
    news.note_items(sid, items, complete)


def titles(client, **params):
    return [e["title"] for e in client.get("/api/news", params=params).json()["items"]]


def test_the_first_sync_is_quiet_and_later_ones_tell(client, add_source):
    assert client.get("/api/news").json() == {"canvas": False, "unread": 0, "items": []}
    sid = add_source("Canvas", kind="canvas", items=[])
    sync(sid, [item(1), item(2)])
    assert client.get("/api/news").json() == {"canvas": True, "unread": 0, "items": []}
    sync(sid, [item(1), item(2), item(3)])
    sync(sid, [item(1), item(2), item(3)])            # every 15 minutes: the same one isn't news twice
    r = client.get("/api/news").json()
    assert r["unread"] == 1 and [e["title"] for e in r["items"]] == ["HW 3"]
    assert r["items"][0]["extendedProps"]["sourceKind"] == "canvas"


def test_opening_it_clears_the_number_but_keeps_the_list(client, add_source):
    sid = add_source("Canvas", kind="canvas", items=[])
    sync(sid, [item(1)])
    sync(sid, [item(1), item(2)])
    shown = client.get("/api/news").json()["items"][0]["found"]
    sync(sid, [item(1), item(2), item(3)])            # arrives while the list is open: must stay unread
    client.post("/api/news/seen", json={"upto": shown})
    r = client.get("/api/news").json()
    assert r["unread"] == 1 and [(e["title"], e["unread"]) for e in r["items"]] == [("HW 3", True), ("HW 2", False)]
    client.post("/api/news/seen", json={"upto": "2000"})          # never backwards
    client.post("/api/news/seen", json={"upto": "9999"})          # nor into the future
    sync(sid, [item(i) for i in range(1, 5)])
    assert client.get("/api/news").json()["unread"] == 1
    assert "news_seen" not in client.get("/api/settings").json()


def test_a_course_that_could_not_be_read_is_not_news_when_it_returns(client, add_source):
    sid = add_source("Canvas", kind="canvas", items=[])
    sync(sid, [item(1)], complete=False)
    sync(sid, [item(1), item(2)])                     # the other course answers now: still the first memory
    assert titles(client) == []
    sync(sid, [item(1)], complete=False)              # gone for one sync, then back
    sync(sid, [item(1), item(2)])
    assert titles(client) == []


def test_past_and_removed_assignments_are_left_out(client, add_source):
    sid = add_source("Canvas", kind="canvas", items=[])
    sync(sid, [])
    sync(sid, [item(1, days=-2), item(2), item(3)])
    sync(sid, [item(1, days=-2), item(3)])            # HW 2 was deleted in Canvas
    assert titles(client) == ["HW 3"]


def test_only_for_the_chosen_person_and_only_canvas(client, add_source, member):
    ann, bo = member("Ann"), member("Bo")
    sid = add_source("Canvas", kind="canvas", items=[], member_id=ann)
    ics = add_source("Google")
    sync(sid, [])
    sync(sid, [item(1)])
    news.note_items(ics, [item(9)])
    news.note_items(ics, [item(8)])
    assert titles(client) == titles(client, member=ann) == ["HW 1"] and titles(client, member=bo) == []
    client.delete(f"/api/sources/{sid}")
    with closing(store.db()) as c:
        assert c.execute("SELECT COUNT(*) FROM source_news WHERE source_id=?", (sid,)).fetchone()[0] == 0


def test_a_real_canvas_sync_fills_the_bell(client, add_source, monkeypatch):
    import asyncio
    from app import feeds
    rows = [{"id": 7, "name": "Essay", "due_at": item(7)["due"], "html_url": "https://school.test/courses/1/assignments/7"}]

    async def fake(http, base, path, params):
        return [{"id": 1, "course_code": "CSE 1"}] if path == "/api/v1/courses" else list(rows)
    monkeypatch.setattr(feeds, "_canvas_get_all", fake)
    sid = add_source("Canvas", kind="canvas", items=[], url="https://school.test")
    asyncio.run(feeds.sync_source(sid))
    rows.append({"id": 8, "name": "Quiz", "due_at": item(8)["due"], "html_url": "https://school.test/courses/1/assignments/8"})
    rows.append({"id": 9, "name": "No date yet", "due_at": None})
    asyncio.run(feeds.sync_source(sid))
    r = client.get("/api/news").json()
    assert [e["title"] for e in r["items"]] == ["[CSE 1] Quiz"]
    assert r["items"][0]["extendedProps"]["url"].endswith("/assignments/8")
