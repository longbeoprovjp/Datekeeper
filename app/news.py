"""The bell: assignments that newly appeared in a Canvas calendar (one connected with an access token).

Each sync compares what Canvas sent with every assignment seen before. A calendar's first complete sync only fills
that memory, so connecting one (or updating the app) doesn't announce a whole semester. Like reminders, what's new is
shared by the home: once the list has been opened on one device, the number is gone on the others."""

import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.members import _visible
from app.store import db


router = APIRouter()

KEEP_DAYS = 30


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def note_items(source_id, items, complete=True):
    """Remember this source's assignments; the ones never seen before are news. `complete` is False when some courses
    couldn't be read: the first memory then stays open, so those courses aren't announced when they come back."""
    now = _now()
    with closing(db()) as c:
        row = c.execute("SELECT news_from FROM sources WHERE id=?", (source_id,)).fetchone()
        if not row:
            return
        first = row["news_from"] is None
        c.executemany(
            "INSERT OR IGNORE INTO source_news (source_id,uid,first_seen) VALUES (?,?,?)",
            [(source_id, it["id"], None if first else now) for it in items],
        )
        if first and complete:
            c.execute("UPDATE sources SET news_from=? WHERE id=?", (now, source_id))
        c.commit()


@router.get("/api/news")
def news(member: Optional[int] = None):
    """New Canvas assignments of the last 30 days that aren't due yet, newest first."""
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=KEEP_DAYS)).isoformat()
    out = []
    with closing(db()) as c:
        seen = (c.execute("SELECT value FROM settings WHERE key='news_seen'").fetchone() or [""])[0]
        sources = c.execute("SELECT id,name,items,tag,member_id FROM sources WHERE kind='canvas'").fetchall()
        fresh = {(r["source_id"], r["uid"]): r["first_seen"]
                 for r in c.execute("SELECT * FROM source_news WHERE first_seen >= ?", (since,))}
    for s in sources:
        if not _visible(s["member_id"], s["tag"], member, None):
            continue
        try:
            items = json.loads(s["items"] or "[]")
        except ValueError:
            continue
        for it in items:
            found = fresh.get((s["id"], it["id"]))
            if not found or datetime.fromisoformat(it["due"].replace("Z", "+00:00")) < now:
                continue
            out.append({
                "key": f"news-{s['id']}-{it['id']}", "found": found, "unread": found > seen,
                "title": it["title"], "start": it["due"], "end": None, "allDay": False,
                "extendedProps": {"source": s["name"], "tag": s["tag"], "memberId": s["member_id"], "sourceKind": "canvas",
                                  "location": "", "description": it["description"], "url": it["url"]},
            })
    out.sort(key=lambda e: e["start"])
    out.sort(key=lambda e: e["found"], reverse=True)
    return {"canvas": bool(sources), "unread": sum(e["unread"] for e in out), "items": out[:100]}


class SeenIn(BaseModel):
    upto: str   # "found" of the newest one that was on the screen, so nothing that arrived since is lost


@router.post("/api/news/seen")
def news_seen(body: SeenIn):
    upto = min(body.upto[:40], _now())
    with closing(db()) as c:
        c.execute(
            "INSERT INTO settings (key,value) VALUES ('news_seen',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value WHERE excluded.value > settings.value",
            (upto,),
        )
        c.commit()
    return {"ok": True}
