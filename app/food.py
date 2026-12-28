"""Food in the fridge, freezer and pantry: expiry, use-soon alarm, statistics."""

import re
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.members import check_member
from app.scanning import _check_barcode, _remember_barcode
from app.shopping import _shop_tick
from app.store import FOOD_PLACES, db, get_settings, set_setting
from app.util import _day, _norm


router = APIRouter()

# ---------- food ----------
#
# A food item has a "bought on" date and an expiry. You can give the expiry date OR how many days it lasts
# (the other is worked out). Once opened it may have a shorter "use within N days after opening" limit; the
# earlier of the two is what counts. "Intended time" = start (bought, or opened) up to that effective expiry,
# and an item is "use soon" when 20% (configurable) or less of that is left.

FOOD_COLORS = {"expired": "#c0392b", "soon": "#e08a00", "fresh": "#2f9e5b"}


class FoodIn(BaseModel):
    name: str
    category: str = "Other"
    place: str = "Fridge"
    bought_on: Optional[str] = None
    expires_on: Optional[str] = None
    shelf_days: Optional[int] = None
    open_days: Optional[int] = None
    opened_on: Optional[str] = None
    member_id: Optional[int] = None
    notes: str = ""
    barcode: Optional[str] = None


def _canon_type(c, name):
    """Use the existing spelling of a type if there is one; otherwise it becomes a new custom type."""
    name = (name or "").strip()[:40] or "Other"
    for row in c.execute("SELECT name FROM food_types").fetchall():
        if row[0].casefold() == name.casefold():
            return row[0]
    c.execute("INSERT INTO food_types (name, builtin, position) VALUES (?, 0, 0)", (name,))
    return name


def _check_food(f, c):
    name = f.name.strip()[:120]
    if not name:
        raise HTTPException(400, "Name is required")
    if f.place not in FOOD_PLACES:
        raise HTTPException(400, "Pick Fridge, Freezer or Pantry")
    bought = _day(f.bought_on) if f.bought_on else date.today()
    if f.expires_on:
        exp = _day(f.expires_on)
        if exp < bought:
            raise HTTPException(400, "The expiry date is before the day it was bought")
        days = (exp - bought).days
    elif f.shelf_days is not None:
        if not 0 <= f.shelf_days <= 3650:
            raise HTTPException(400, "Days must be between 0 and 3650")
        days = f.shelf_days
        if days > (date.max - bought).days:
            raise HTTPException(400, "That date is too far away")
        exp = bought + timedelta(days=days)
    else:
        raise HTTPException(400, "Enter an expiry date or how many days it lasts")
    if f.open_days is not None and not 1 <= f.open_days <= 365:
        raise HTTPException(400, "Days after opening must be between 1 and 365")
    opened = _day(f.opened_on) if f.opened_on else None
    if opened and f.open_days and f.open_days > (date.max - opened).days:
        raise HTTPException(400, "That date is too far away")
    return {
        "name": name,
        "category": _canon_type(c, f.category),
        "place": f.place,
        "bought_on": bought.isoformat(),
        "expires_on": exp.isoformat(),
        "shelf_days": days,
        "open_days": f.open_days,
        "opened_on": opened.isoformat() if opened else None,
        "member_id": check_member(c, f.member_id),
        "notes": (f.notes or "").strip()[:500],
        "barcode": _check_barcode(f.barcode) if f.barcode else None,
    }


def _remember(c, d):
    """Remember the last durations used for this food name and for this type (to pre-fill next time)."""
    for key in (f"name:{_norm(d['name'])}", f"type:{_norm(d['category'])}"):
        c.execute(
            "INSERT INTO food_memory (key,category,place,shelf_days,open_days) VALUES (?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET category=excluded.category, place=excluded.place, "
            "shelf_days=excluded.shelf_days, open_days=excluded.open_days",
            (key, d["category"], d["place"], d["shelf_days"], d["open_days"]),
        )


def _food_pct():
    try:
        return min(50, max(5, int(get_settings()["food_alarm_pct"])))
    except (ValueError, KeyError):
        return 20


def _food_view(r, today, pct):
    bought, exp = date.fromisoformat(r["bought_on"]), date.fromisoformat(r["expires_on"])
    eff, start, basis = exp, bought, "date"
    if r["opened_on"] and r["open_days"]:
        opened = date.fromisoformat(r["opened_on"])
        opened_exp = opened + timedelta(days=r["open_days"]) if r["open_days"] <= (date.max - opened).days else exp
        if opened_exp < exp:  # opened food that must be used sooner than the sealed date
            eff, start, basis = opened_exp, opened, "opened"
    total = max(1, (eff - start).days)
    left = (eff - today).days
    if r["status"] != "active":
        state = r["status"]
    elif left < 0:
        state = "expired"
    elif left <= total * pct / 100:
        state = "soon"
    else:
        state = "fresh"
    return {
        "id": r["id"],
        "name": r["name"],
        "category": r["category"],
        "place": r["place"],
        "bought_on": r["bought_on"],
        "expires_on": r["expires_on"],
        "effective_expires": eff.isoformat(),
        "basis": basis,  # "opened" when the after-opening limit is what applies
        "shelf_days": r["shelf_days"],
        "open_days": r["open_days"],
        "opened_on": r["opened_on"],
        "status": r["status"],
        "status_on": r["status_on"],
        "member_id": r["member_id"],
        "notes": r["notes"],
        "days_left": left,
        "total_days": total,
        "fraction_left": round(max(0.0, min(1.0, left / total)), 3),
        "state": state,
    }


@router.get("/api/food/types")
def food_types():
    with closing(db()) as c:
        rows = c.execute("SELECT name FROM food_types ORDER BY builtin DESC, position, name COLLATE NOCASE").fetchall()
    return [r[0] for r in rows]


class TypeIn(BaseModel):
    name: str


@router.post("/api/food/types")
def add_food_type(t: TypeIn):
    if not t.name.strip():
        raise HTTPException(400, "Name is required")
    with closing(db()) as c:
        name = _canon_type(c, t.name)
        c.commit()
    return {"name": name}


@router.get("/api/food/names")
def food_names():
    with closing(db()) as c:
        rows = c.execute("SELECT name FROM foods GROUP BY name COLLATE NOCASE ORDER BY MAX(id) DESC LIMIT 200").fetchall()
    return [r[0] for r in rows]


@router.get("/api/food/suggest")
def food_suggest(name: str = "", category: str = ""):
    """What you used last time for this food (or, failing that, this type), to pre-fill the form."""
    with closing(db()) as c:
        row, source = None, ""
        if name.strip():
            row = c.execute("SELECT * FROM food_memory WHERE key=?", (f"name:{_norm(name.strip())}",)).fetchone()
            source = "name"
        if row is None and category.strip():
            row = c.execute("SELECT * FROM food_memory WHERE key=?", (f"type:{_norm(category.strip())}",)).fetchone()
            source = "type"
    return {**dict(row), "from": source} if row else {}


@router.get("/api/food/events")
def food_events(start: str, end: str, member: Optional[int] = None):
    """Active food as all-day events on the day each one effectively expires (for the food calendar / overlay)."""
    lo, hi = _day(start), _day(end)
    today, pct = date.today(), _food_pct()
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM foods WHERE status='active'").fetchall()
    out = []
    for r in rows:
        v = _food_view(r, today, pct)
        if member is not None and v["member_id"] is not None and v["member_id"] != member:
            continue
        eff = date.fromisoformat(v["effective_expires"])
        if not lo <= eff < hi:
            continue
        out.append(
            {
                "id": f"food-{v['id']}",
                "title": f"Expires: {v['name']}",
                "start": v["effective_expires"],
                "allDay": True,
                "color": FOOD_COLORS[v["state"]],
                "extendedProps": {
                    "isFood": True,
                    "foodId": v["id"],
                    "source": "Food",
                    "sourceKind": "food",
                    "state": v["state"],
                    "category": v["category"],
                },
            }
        )
    return out


@router.get("/api/food/alarm")
def food_alarm():
    """Food that has reached the alarm threshold, plus whether this morning's alarm time has passed."""
    s, now = get_settings(), datetime.now()
    try:
        hh, mm = s["food_alarm_time"].split(":")
        fire_at = dtime(int(hh), int(mm))
    except ValueError:
        fire_at = dtime(6, 0)
    today, pct = date.today(), _food_pct()
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM foods WHERE status='active'").fetchall()
    items = [v for v in (_food_view(r, today, pct) for r in rows) if v["state"] in ("soon", "expired")]
    items.sort(key=lambda v: (v["days_left"], v["name"].casefold()))
    return {
        "enabled": s["food_alarm_on"] == "1",
        "time": s["food_alarm_time"],
        "pct": pct,
        "fired": now.time() >= fire_at,
        "dismissed": s.get("food_alarm_dismissed") == today.isoformat(),
        "today": today.isoformat(),
        "items": items,
    }


@router.post("/api/food/alarm/dismiss")
def food_alarm_dismiss():
    set_setting("food_alarm_dismissed", date.today().isoformat())
    return {"ok": True}


@router.get("/api/food/stats")
def food_stats(months: int = 6, member: Optional[int] = None):
    """What happened to your food: used up vs tossed per month, what gets tossed most, and by type."""
    months = max(1, min(months, 24))
    today = date.today()
    y, m = today.year, today.month - (months - 1)
    while m < 1:
        y, m = y - 1, m + 12
    first = date(y, m, 1)
    keys = []
    for _ in range(months):
        keys.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    per_month = {k: {"month": k, "used": 0, "tossed": 0} for k in keys}
    tossed_names, types = {}, {}
    with closing(db()) as c:
        rows = c.execute(
            "SELECT name, category, status, status_on, member_id FROM foods WHERE status IN ('used','tossed') AND status_on >= ?",
            (first.isoformat(),),
        ).fetchall()
        expired_now = sum(
            1 for r in c.execute("SELECT * FROM foods WHERE status='active'").fetchall()
            if _food_view(r, today, 100)["days_left"] < 0
            and (member is None or r["member_id"] is None or r["member_id"] == member)
        )
    for r in rows:
        if member is not None and r["member_id"] is not None and r["member_id"] != member:
            continue
        k = r["status_on"][:7]
        if k in per_month:
            per_month[k][r["status"]] += 1
        t = types.setdefault(r["category"], {"category": r["category"], "used": 0, "tossed": 0})
        t[r["status"]] += 1
        if r["status"] == "tossed":
            key = _norm(r["name"])
            entry = tossed_names.setdefault(key, {"name": r["name"], "count": 0})
            entry["count"] += 1
    used = sum(v["used"] for v in per_month.values())
    tossed = sum(v["tossed"] for v in per_month.values())
    return {
        "since": first.isoformat(),
        "months": list(per_month.values()),
        "used": used,
        "tossed": tossed,
        "waste_pct": round(100 * tossed / (used + tossed)) if used + tossed else None,
        "expired_now": expired_now,
        "top_tossed": sorted(tossed_names.values(), key=lambda v: (-v["count"], v["name"].casefold()))[:8],
        "by_type": sorted(types.values(), key=lambda v: (-(v["used"] + v["tossed"]), v["category"].casefold())),
    }


@router.get("/api/food")
def list_food(
    status: str = "active",  # active (expired+soon+fresh) | expired | soon | fresh | used | tossed | all
    category: Optional[str] = None,
    place: Optional[str] = None,
    member: Optional[int] = None,
    q: str = "",
    by: str = "keyword",
):
    today, pct = date.today(), _food_pct()
    needle = _norm(q.strip())
    words = re.findall(r"\w+", needle)
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM foods").fetchall()
    active, done = [], []
    for r in rows:
        v = _food_view(r, today, pct)
        live = v["state"] in ("expired", "soon", "fresh")
        if status == "active" and not live:
            continue
        if status not in ("active", "all") and v["state"] != status:
            continue
        if category and v["category"].casefold() != category.casefold():
            continue
        if place and v["place"] != place:
            continue
        if member is not None and v["member_id"] is not None and v["member_id"] != member:
            continue
        if words:
            if by == "category":
                if needle not in _norm(v["category"]):
                    continue
            else:
                tokens = re.findall(r"\w+", _norm(" ".join([v["name"], v["category"], v["place"], v["notes"]])))
                if not all(any(t.startswith(w) for t in tokens) for w in words):
                    continue
        (active if live else done).append(v)
    active.sort(key=lambda v: (v["days_left"], v["name"].casefold()))
    done.sort(key=lambda v: v["status_on"] or "", reverse=True)
    return active + done


@router.post("/api/food")
def create_food(f: FoodIn):
    with closing(db()) as c:
        d = _check_food(f, c)
        cur = c.execute(
            "INSERT INTO foods (name,category,place,bought_on,expires_on,shelf_days,open_days,opened_on,member_id,notes,barcode,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (d["name"], d["category"], d["place"], d["bought_on"], d["expires_on"], d["shelf_days"], d["open_days"],
             d["opened_on"], d["member_id"], d["notes"], d["barcode"], datetime.now(timezone.utc).isoformat()),
        )
        _remember(c, d)
        if d["barcode"]:
            _remember_barcode(c, d)
        ticked = _shop_tick(c, d["name"])
        c.commit()
    return {"id": cur.lastrowid, "ticked": ticked}


@router.get("/api/food/{food_id}")
def get_food(food_id: int):
    with closing(db()) as c:
        r = c.execute("SELECT * FROM foods WHERE id=?", (food_id,)).fetchone()
    if not r:
        raise HTTPException(404, "no such food")
    return _food_view(r, date.today(), _food_pct())


@router.put("/api/food/{food_id}")
def update_food(food_id: int, f: FoodIn):
    with closing(db()) as c:
        d = _check_food(f, c)
        cur = c.execute(
            "UPDATE foods SET name=?,category=?,place=?,bought_on=?,expires_on=?,shelf_days=?,open_days=?,opened_on=?,"
            "member_id=?,notes=? WHERE id=?",
            (d["name"], d["category"], d["place"], d["bought_on"], d["expires_on"], d["shelf_days"], d["open_days"],
             d["opened_on"], d["member_id"], d["notes"], food_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "no such food")
        _remember(c, d)
        c.commit()
    return {"ok": True}


class OpenIn(BaseModel):
    opened: bool = True


@router.post("/api/food/{food_id}/open")
def open_food(food_id: int, body: OpenIn):
    with closing(db()) as c:
        r = c.execute("SELECT open_days FROM foods WHERE id=?", (food_id,)).fetchone()
        if not r:
            raise HTTPException(404, "no such food")
        if body.opened and not r["open_days"]:
            raise HTTPException(400, "Set 'use within N days after opening' (Edit) before marking it opened")
        if body.opened:
            c.execute("UPDATE foods SET opened_on=COALESCE(opened_on, ?) WHERE id=?", (date.today().isoformat(), food_id))
        else:
            c.execute("UPDATE foods SET opened_on=NULL WHERE id=?", (food_id,))
        c.commit()
    return {"ok": True}


class StatusIn(BaseModel):
    status: str  # active | used | tossed


@router.post("/api/food/{food_id}/status")
def set_food_status(food_id: int, body: StatusIn):
    if body.status not in ("active", "used", "tossed"):
        raise HTTPException(400, "status must be active, used or tossed")
    with closing(db()) as c:
        cur = c.execute(
            "UPDATE foods SET status=?, status_on=? WHERE id=?",
            (body.status, None if body.status == "active" else date.today().isoformat(), food_id),
        )
        c.commit()
    if cur.rowcount == 0:
        raise HTTPException(404, "no such food")
    return {"ok": True}


class FoodBulkIn(BaseModel):
    ids: list[int]
    action: str  # used | tossed | active | delete
    on: Optional[str] = None


@router.post("/api/food/bulk")
def food_bulk(body: FoodBulkIn):
    """Mark several items used up / tossed / back to active, or delete them, all at once (all or nothing)."""
    ids = sorted(set(body.ids))
    if not ids:
        raise HTTPException(400, "Pick at least one item")
    if len(ids) > 1000:
        raise HTTPException(400, "That's too many at once (1000 at most)")
    if body.action not in ("used", "tossed", "active", "delete"):
        raise HTTPException(400, "action must be used, tossed, active or delete")
    marks = ",".join("?" * len(ids))
    with closing(db()) as c:
        if body.action == "delete":
            cur = c.execute(f"DELETE FROM foods WHERE id IN ({marks})", ids)
        else:
            on = None if body.action == "active" else date.today().isoformat()
            if body.action != "active" and body.on is not None:
                on = _day(body.on).isoformat()
                if on > date.today().isoformat():
                    raise HTTPException(400, "That date is in the future")
            cur = c.execute(f"UPDATE foods SET status=?, status_on=? WHERE id IN ({marks})", [body.action, on, *ids])
        c.commit()
    return {"changed": cur.rowcount}


@router.delete("/api/food/{food_id}")
def delete_food(food_id: int):
    with closing(db()) as c:
        c.execute("DELETE FROM foods WHERE id=?", (food_id,))
        c.commit()
    return {"ok": True}
