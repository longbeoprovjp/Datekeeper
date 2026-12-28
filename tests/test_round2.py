import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from fastapi import HTTPException

from app import members, news, scanning, shopping, store


def test_barcode_lookup_keeps_user_name_saved_during_lookup(client, monkeypatch):
    code = "123456789012"
    with closing(store.db()) as c:
        c.execute(
            "INSERT INTO barcodes (code,name,brand,quantity,category,image,source,fetched_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (code, "Old", "", "", "", "", "off", "2000-01-01T00:00:00+00:00"),
        )
        c.commit()

    async def save_user_name(found_code):
        with closing(store.db()) as c:
            c.execute(
                "INSERT INTO barcodes (code,name,brand,quantity,category,image,source,fetched_at) "
                "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(code) DO UPDATE SET name='Saved',source='user'",
                (found_code, "Saved", "", "", "", "", "user", "2026-01-01T00:00:00+00:00"),
            )
            c.commit()
        return {"name": "Outside Name", "brand": "", "quantity": "", "category": "", "image": ""}

    monkeypatch.setattr(scanning, "_off_lookup", save_user_name)
    result = asyncio.run(scanning.barcode_lookup(code, refresh=True))
    assert result["name"] == "Saved"
    assert result["source"] == "user"


def at_once(*calls):
    """Run the calls at the same moment; returns their results (or the exception each ended with)."""
    barrier = threading.Barrier(len(calls))

    def go(call):
        barrier.wait(timeout=10)
        try:
            return call()
        except HTTPException as e:
            return e

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(go, calls))


def test_two_edits_of_one_shopping_item_both_stay(client):
    for i in range(25):
        item_id = client.post("/api/shopping", json={"name": f"Milk {i}"}).json()["id"]
        at_once(lambda: shopping.change_shopping(item_id, shopping.ShopPatch(done=True)),
                lambda: shopping.change_shopping(item_id, shopping.ShopPatch(note="two")))
        with closing(store.db()) as c:
            assert tuple(c.execute("SELECT done, note FROM shopping WHERE id=?", (item_id,)).fetchone()) == (1, "two")


def test_the_same_member_added_twice_at_once(client):
    for i in range(25):
        got = at_once(lambda: members.add_member(members.MemberIn(name=f"Alex{i}")),
                      lambda: members.add_member(members.MemberIn(name=f"alex{i}")))
        assert sorted(type(g).__name__ for g in got) == ["HTTPException", "dict"]


def test_news_seen_only_moves_forward(client):
    for upto, saved in (("2026-02-02", "2026-02-02"), ("2026-02-01", "2026-02-02"), ("2026-02-03", "2026-02-03")):
        news.news_seen(news.SeenIn(upto=upto))
        with closing(store.db()) as c:
            assert c.execute("SELECT value FROM settings WHERE key='news_seen'").fetchone()[0] == saved
