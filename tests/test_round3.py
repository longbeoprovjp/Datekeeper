import asyncio
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException

from app import feeds, food, shopping, store
from tests.helpers import d


FOOD_JS = Path(__file__).resolve().parents[1] / "app" / "static" / "food.js"


class FakeClient:
    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass


def test_food_date_overflow(client):
    with closing(store.db()) as c:
        for fields in (
            {"opened_on": "9999-12-31", "open_days": 1, "shelf_days": 7},
            {"bought_on": "9999-12-31", "shelf_days": 1},
        ):
            with pytest.raises(HTTPException) as exc:
                food._check_food(food.FoodIn(name="Milk", **fields), c)
            assert exc.value.status_code == 400
            assert exc.value.detail == "That date is too far away"

    r = client.post("/api/food", json={"name": "Milk", "shelf_days": 7, "open_days": 1})
    assert r.status_code == 200, r.text
    with closing(store.db()) as c:
        c.execute("UPDATE foods SET opened_on='9999-12-31'")
        c.commit()
        row = c.execute("SELECT * FROM foods").fetchone()
        view = food._food_view(row, date.today(), 20)
    assert view["effective_expires"] == row["expires_on"]
    assert view["basis"] == "date"


def test_bulk_undo_keeps_status_date(client):
    r = client.post("/api/food", json={"name": "Milk", "shelf_days": 7, "bought_on": d(-60)})
    assert r.status_code == 200, r.text
    with closing(store.db()) as c:
        item_id = c.execute("SELECT id FROM foods").fetchone()[0]
    for action in ("used", "tossed"):
        body = {"ids": [item_id], "action": action}
        assert client.post("/api/food/bulk", json=body).status_code == 200
        assert client.post("/api/food/bulk", json={**body, "action": "active"}).status_code == 200
        assert client.post("/api/food/bulk", json={**body, "on": d(-40)}).status_code == 200
        with closing(store.db()) as c:
            row = c.execute("SELECT status, status_on FROM foods WHERE id=?", (item_id,)).fetchone()
            assert tuple(row) == (action, d(-40))
        for on in (d(1), "bad-date"):
            assert client.post("/api/food/bulk", json={**body, "on": on}).status_code == 400
    js = FOOD_JS.read_text()
    assert "[it.status, it.status_on]" in js
    assert "await foodBulk(st, ids, on)" in js


def test_sync_same_source_is_serial(add_source, monkeypatch):
    sid = add_source()
    calls = []
    monkeypatch.setattr(feeds, "_locks", {}, raising=False)

    async def run():
        started = asyncio.Event()
        release = asyncio.Event()

        class Client(FakeClient):
            async def get(self, url):
                n = len(calls) + 1
                calls.append(n)
                if n == 1:
                    started.set()
                    await release.wait()
                text = f"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:feed-{n}\r\nEND:VCALENDAR\r\n"
                return httpx.Response(200, text=text, request=httpx.Request("GET", url))

        monkeypatch.setattr(feeds.httpx, "AsyncClient", Client)
        first = asyncio.create_task(feeds.sync_source(sid))
        await asyncio.wait_for(started.wait(), 2)
        second = asyncio.create_task(feeds.sync_source(sid))
        await asyncio.sleep(0)
        overlapping = len(calls) > 1
        release.set()
        await asyncio.gather(first, second)
        assert not overlapping

    asyncio.run(run())
    assert calls == [1, 2]
    with closing(store.db()) as c:
        row = c.execute("SELECT ics FROM sources WHERE id=?", (sid,)).fetchone()
        assert "feed-2" in row["ics"]


def test_deleted_source_stays_out_of_index(add_source, monkeypatch):
    sid = add_source()
    canvas = add_source(kind="canvas", url="https://canvas.test")
    reindex = feeds._try_reindex
    indexed = Mock(wraps=reindex)
    noted = Mock()
    monkeypatch.setattr(feeds, "_try_reindex", indexed)
    monkeypatch.setattr(feeds, "note_items", noted)

    class Client(FakeClient):
        async def get(self, url, **kwargs):
            request = httpx.Request("GET", url)
            if url.startswith("https://canvas.test"):
                feeds.delete_source(canvas)
                return httpx.Response(200, json=[], request=request)
            feeds.delete_source(sid)
            text = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:test\r\nEND:VCALENDAR\r\n"
            return httpx.Response(200, text=text, request=request)

    monkeypatch.setattr(feeds.httpx, "AsyncClient", Client)

    async def run():
        await feeds.sync_source(sid)
        await feeds.sync_source(canvas)

    asyncio.run(run())
    indexed.assert_not_called()
    noted.assert_not_called()
    reindex(sid, lambda: [("event", "Old event", "", "", d(), d(1), 1, "")])
    with closing(store.db()) as c:
        assert c.execute("SELECT count(*) FROM sources").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM feed_events").fetchone()[0] == 0


def test_shopping_add_holds_write_lock(client, monkeypatch):
    original = shopping._shop_add
    checked = []

    def check_lock(c, name, *args):
        with closing(sqlite3.connect(store.DB_PATH, timeout=0)) as other:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("BEGIN IMMEDIATE")
        checked.append(name)
        return original(c, name, *args)

    monkeypatch.setattr(shopping, "_shop_add", check_lock)
    assert client.post("/api/shopping", json={"name": "Milk"}).status_code == 200
    assert client.post("/api/shopping/add-many", json={"names": ["Eggs"]}).status_code == 200
    assert checked == ["Milk", "Eggs"]


def test_shopping_many_limit(client):
    names = [f"Item {i}" for i in range(201)]
    r = client.post("/api/shopping/add-many", json={"names": names})
    assert r.status_code == 200, r.text
    assert r.json() == {"added": 201, "already": 0}
    r = client.post("/api/shopping/add-many", json={"names": ["Extra"] * 1001})
    assert r.status_code == 400
    assert r.json()["detail"] == "That's too many at once (1000 at most)"
    assert {it["name"] for it in client.get("/api/shopping").json()} == set(names)


def test_suggestions_ignore_stale_results():
    js = FOOD_JS.read_text()
    assert "let suggestRun = 0;" in js
    reset = js.split("function resetFoodForm() {", 1)[1].split("\n}", 1)[0]
    assert "suggestRun++" in reset
    suggest = js.split("async function suggestFor(fromName) {", 1)[1].split("\n}", 1)[0]
    assert suggest.index("const run = ++suggestRun;") < suggest.index("await api(")
    assert suggest.index("await api(") < suggest.index("if (run !== suggestRun || foodEditing) return;")
    assert suggest.index("if (run !== suggestRun || foodEditing) return;") < suggest.index("if (!s.from)")
    close = js.split("$('foodDialog').addEventListener('close',", 1)[1].split("});", 1)[0]
    assert "suggestRun++" in close


def test_shopping_groups_allow_constructor():
    js = FOOD_JS.read_text()
    render = js.split("function renderShopping() {", 1)[1].split("\n}", 1)[0]
    assert "const groups = Object.create(null);" in render


def test_canvas_shows_the_score(add_source, monkeypatch):
    sid = add_source(kind="canvas", url="https://canvas.test")

    async def fake(client, base, path, params):
        if path.endswith("/courses"):
            return [{"id": 1, "course_code": "MATH"}]
        return [{"id": 2, "name": "HW", "due_at": "2026-01-05T06:00:00Z", "points_possible": 10,
                 "submission": {"submitted_at": "2026-01-04T00:00:00Z", "score": 9}}]

    monkeypatch.setattr(feeds, "_canvas_get_all", fake)
    asyncio.run(feeds.sync_canvas(sid, "https://canvas.test", "test"))
    with closing(store.db()) as c:
        assert "Submitted - score 9/10" in c.execute("SELECT items FROM sources WHERE id=?", (sid,)).fetchone()["items"]
