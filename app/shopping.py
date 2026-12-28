"""The shopping list (ticked off when matching food is added)."""

import re
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.store import db
from app.util import _norm


router = APIRouter()

# ---------- shopping list ----------
#
# Things to buy, grouped by food type (roughly the shop's aisles). Adding food whose name is on the list ticks it off,
# so scanning groceries in the shop (or when you get home) clears the list as you go.

class ShopIn(BaseModel):
    name: str
    category: Optional[str] = None
    note: str = ""


class ShopPatch(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    note: Optional[str] = None
    done: Optional[bool] = None


class ShopNames(BaseModel):
    names: list[str]


def _shop_key(name):
    """Same item for the list: accents, case and a plural "s" don't matter ("Eggs" = "egg")."""
    k = re.sub(r"\s+", " ", _norm(name)).strip()
    return k[:-1] if len(k) > 3 and k.endswith("s") and not k.endswith("ss") else k


def _shop_view(r):
    return {"id": r["id"], "name": r["name"], "category": r["category"], "note": r["note"], "done": bool(r["done"]),
            "done_on": r["done_on"]}


def _shop_add(c, name, category=None, note=""):
    """Add to the list, or return the item already on it. Returns (row id, added?)."""
    name = re.sub(r"\s+", " ", (name or "").strip())[:120]
    if not name:
        raise HTTPException(400, "Name is required")
    key = _shop_key(name)
    for r in c.execute("SELECT id, name FROM shopping WHERE done=0").fetchall():
        if _shop_key(r["name"]) == key:
            return r["id"], False
    if not category:   # the type you gave this food last time, if any
        mem = c.execute("SELECT category FROM food_memory WHERE key=?", (f"name:{_norm(name)}",)).fetchone()
        category = mem["category"] if mem and mem["category"] else "Other"
    cur = c.execute(
        "INSERT INTO shopping (name, category, note, created_at) VALUES (?,?,?,?)",
        (name, category.strip()[:40] or "Other", (note or "").strip()[:200], datetime.now(timezone.utc).isoformat()),
    )
    return cur.lastrowid, True


def _shop_tick(c, name):
    """Tick off whatever on the list matches food that was just added. Returns the names ticked."""
    key, ticked = _shop_key(name), []
    for r in c.execute("SELECT id, name FROM shopping WHERE done=0").fetchall():
        if _shop_key(r["name"]) == key:
            c.execute("UPDATE shopping SET done=1, done_on=? WHERE id=?", (date.today().isoformat(), r["id"]))
            ticked.append(r["name"])
    return ticked


@router.get("/api/shopping")
def shopping_list():
    """Still to buy (by type, then name), then what's been ticked off in the last week."""
    week_ago = (date.today() - timedelta(days=7)).isoformat()
    with closing(db()) as c:
        rows = c.execute(
            "SELECT * FROM shopping WHERE done=0 OR done_on >= ? ORDER BY done, category COLLATE NOCASE, name COLLATE NOCASE",
            (week_ago,),
        ).fetchall()
    return [_shop_view(r) for r in rows]


@router.post("/api/shopping")
def add_shopping(item: ShopIn):
    with closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        item_id, added = _shop_add(c, item.name, item.category, item.note)
        c.commit()
        row = c.execute("SELECT * FROM shopping WHERE id=?", (item_id,)).fetchone()
    return {**_shop_view(row), "added": added}


@router.post("/api/shopping/add-many")
def add_shopping_many(body: ShopNames):
    names = [n for n in body.names if n.strip()]
    if not names:
        raise HTTPException(400, "Nothing to add")
    if len(names) > 1000:
        raise HTTPException(400, "That's too many at once (1000 at most)")
    added = already = 0
    with closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        for n in names:
            _, new = _shop_add(c, n)
            added, already = added + new, already + (not new)
        c.commit()
    return {"added": added, "already": already}


@router.patch("/api/shopping/{item_id}")
def change_shopping(item_id: int, body: ShopPatch):
    with closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT * FROM shopping WHERE id=?", (item_id,)).fetchone()
        if not r:
            raise HTTPException(404, "no such item")
        name = re.sub(r"\s+", " ", body.name.strip())[:120] if body.name is not None else r["name"]
        if not name:
            raise HTTPException(400, "Name is required")
        done = r["done"] if body.done is None else int(body.done)
        c.execute(
            "UPDATE shopping SET name=?, category=?, note=?, done=?, done_on=? WHERE id=?",
            (name, (body.category or r["category"]).strip()[:40] or "Other",
             r["note"] if body.note is None else body.note.strip()[:200], done,
             (r["done_on"] or date.today().isoformat()) if done else None, item_id),
        )
        c.commit()
        row = c.execute("SELECT * FROM shopping WHERE id=?", (item_id,)).fetchone()
    return _shop_view(row)


@router.delete("/api/shopping/{item_id}")
def delete_shopping(item_id: int):
    with closing(db()) as c:
        c.execute("DELETE FROM shopping WHERE id=?", (item_id,))
        c.commit()
    return {"ok": True}


@router.post("/api/shopping/clear-done")
def clear_shopping_done():
    with closing(db()) as c:
        cur = c.execute("DELETE FROM shopping WHERE done=1")
        c.commit()
    return {"deleted": cur.rowcount}
