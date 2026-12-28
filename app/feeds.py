"""Calendar feeds: .ics links and Canvas, kept in sync on a timer and indexed for search."""

import asyncio
import json
import os
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlsplit

import httpx
import icalendar
import recurring_ical_events
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.members import check_member, clean_tag
from app.news import note_items
from app.store import db
from app.util import HEX_RE, _iso


router = APIRouter()

SYNC_MINUTES = int(os.environ.get("SYNC_MINUTES", "15"))
_locks = {}


async def sync_source(source_id: int):
    async with _locks.setdefault(source_id, asyncio.Lock()):
        return await _sync_source(source_id)


async def _sync_source(source_id: int):
    with closing(db()) as c:
        row = c.execute("SELECT url,kind,token FROM sources WHERE id=?", (source_id,)).fetchone()
    if not row:
        return
    if row["kind"] == "canvas":
        return await sync_canvas(source_id, row["url"], row["token"])
    url = row["url"].replace("webcal://", "https://", 1)
    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            r = await client.get(url)
            r.raise_for_status()
        icalendar.Calendar.from_ical(r.content)  # validate before saving
        with closing(db()) as c:
            cur = c.execute(
                "UPDATE sources SET ics=?, last_sync=?, last_error=NULL WHERE id=?",
                (r.text, datetime.now(timezone.utc).isoformat(), source_id),
            )
            c.commit()
            if cur.rowcount == 0:
                return
        _try_reindex(source_id, lambda: _ics_rows(r.text))
    except Exception as e:
        with closing(db()) as c:
            c.execute("UPDATE sources SET last_error=? WHERE id=?", (str(e)[:300], source_id))
            c.commit()


async def _canvas_get_all(client, base, path, params):
    """GET a Canvas list endpoint, following pagination but never leaving `base`."""
    out, url = [], f"{base}{path}"
    while url:
        r = await client.get(url, params=params)
        r.raise_for_status()
        data = r.json()
        out.extend(data if isinstance(data, list) else [data])
        params = None
        url = r.links.get("next", {}).get("url")
        if url and not url.startswith(base + "/"):
            break
    return out


async def sync_canvas(source_id: int, base: str, token: str):
    """Pull every course (active AND concluded) and its assignments from the Canvas API."""
    base = base.rstrip("/")
    unreadable = set()
    items = []
    try:
        async with httpx.AsyncClient(
            headers={"Authorization": f"Bearer {token}"}, follow_redirects=False, timeout=30
        ) as client:
            courses = {}
            for state in ("active", "completed"):
                rows = await _canvas_get_all(
                    client, base, "/api/v1/courses", [("enrollment_state", state), ("per_page", "100")]
                )
                for c in rows:
                    if isinstance(c, dict) and c.get("id"):
                        courses[c["id"]] = c
            sem = asyncio.Semaphore(5)

            async def one(cid, course):
                async with sem:
                    try:
                        rows = await _canvas_get_all(
                            client, base, f"/api/v1/courses/{cid}/assignments",
                            [("per_page", "100"), ("include[]", "submission")],
                        )
                    except Exception:
                        unreadable.add(cid)
                        return
                code = course.get("course_code") or course.get("name") or str(cid)
                cname = course.get("name") or code
                for a in rows:
                    if not a.get("due_at"):
                        continue
                    sub = a.get("submission") or {}
                    if sub.get("submitted_at"):
                        status = "Submitted"
                    elif sub.get("missing"):
                        status = "Missing"
                    else:
                        status = "Not submitted"
                    if sub.get("score") is not None and a.get("points_possible") is not None:
                        status += f" - score {sub['score']}/{a['points_possible']}"
                    items.append(
                        {
                            "id": f"{cid}-{a['id']}",
                            "title": f"[{code}] {a.get('name', 'Assignment')}",
                            "due": a["due_at"],
                            "description": f"{cname}\n{status}",
                            "url": _safe_canvas_url(a.get("html_url"), base),
                        }
                    )

            await asyncio.gather(*(one(i, c) for i, c in courses.items()))
        err = f"{len(unreadable)} course(s) could not be read" if unreadable else None
        with closing(db()) as c:
            if unreadable:
                # Keep the last assignments for courses we couldn't read this time.
                row = c.execute("SELECT items FROM sources WHERE id=?", (source_id,)).fetchone()
                try:
                    old = json.loads((row["items"] if row else None) or "[]")
                except (ValueError, TypeError):
                    old = []
                prefixes = tuple(f"{cid}-" for cid in unreadable)
                if isinstance(old, list):
                    items.extend(it for it in old if isinstance(it, dict) and str(it.get("id", "")).startswith(prefixes))
            cur = c.execute(
                "UPDATE sources SET items=?, last_sync=?, last_error=? WHERE id=?",
                (json.dumps(items), datetime.now(timezone.utc).isoformat(), err, source_id),
            )
            c.commit()
            if cur.rowcount == 0:
                return
        try:
            note_items(source_id, items, complete=not unreadable)
        except Exception:
            pass   # the bell never breaks a sync
        _try_reindex(
            source_id,
            lambda: [(it["id"], it["title"], it["description"], "", it["due"], None, 0, it["url"]) for it in items],
        )
    except Exception as e:
        with closing(db()) as c:
            c.execute("UPDATE sources SET last_error=? WHERE id=?", (str(e)[:300], source_id))
            c.commit()


async def sync_all():
    with closing(db()) as c:
        ids = [r["id"] for r in c.execute("SELECT id FROM sources")]
    await asyncio.gather(*(sync_source(i) for i in ids))


async def sync_loop():
    while True:
        await sync_all()
        await asyncio.sleep(SYNC_MINUTES * 60)


class SourceIn(BaseModel):
    name: str
    url: str
    color: str = "#3788d8"
    kind: str = "ics"  # "ics" (feed link) or "canvas" (API token)
    token: Optional[str] = None
    tag: Optional[str] = None
    member_id: Optional[int] = None


@router.get("/api/sources")
def list_sources():
    with closing(db()) as c:
        rows = c.execute("SELECT id,name,url,color,kind,tag,member_id,last_sync,last_error FROM sources").fetchall()
    return [dict(r) for r in rows]


@router.post("/api/sources")
async def add_source(src: SourceIn):
    if not HEX_RE.fullmatch(src.color):
        raise HTTPException(400, "color must be #rrggbb")
    url, token = src.url.strip(), None
    if src.kind == "canvas":
        parts = urlsplit(url if "://" in url else "https://" + url)
        if parts.scheme != "https" or not parts.hostname:
            raise HTTPException(400, "Canvas address must look like https://yourschool.instructure.com")
        url = f"https://{parts.hostname}" + (f":{parts.port}" if parts.port else "")
        token = (src.token or "").strip()
        if not token:
            raise HTTPException(400, "Canvas access token is required")
    elif src.kind == "ics":
        if not url.startswith(("http://", "https://", "webcal://")):
            raise HTTPException(400, "URL must be http(s) or webcal")
    else:
        raise HTTPException(400, "unknown source type")
    with closing(db()) as c:
        member = check_member(c, src.member_id)
        cur = c.execute(
            "INSERT INTO sources (name,url,color,kind,token,tag,member_id) VALUES (?,?,?,?,?,?,?)",
            (src.name, url, src.color, src.kind, token, clean_tag(src.tag), member),
        )
        c.commit()
        sid = cur.lastrowid
    await sync_source(sid)
    return {"id": sid}


@router.delete("/api/sources/{source_id}")
def delete_source(source_id: int):
    with closing(db()) as c:
        c.execute("DELETE FROM feed_events WHERE source_id=?", (source_id,))
        c.execute("DELETE FROM source_news WHERE source_id=?", (source_id,))
        c.execute("DELETE FROM sources WHERE id=?", (source_id,))
        c.commit()
    return {"ok": True}


@router.post("/api/sync")
async def sync_now():
    await sync_all()
    return {"ok": True}


def _canvas_events(r, s, e):
    try:
        items = json.loads(r["items"] or "[]")
    except ValueError:
        return []
    out = []
    for it in items:
        d = datetime.fromisoformat(it["due"].replace("Z", "+00:00")).replace(tzinfo=None)
        if d < s - timedelta(days=1) or d > e + timedelta(days=1):
            continue
        out.append(
            {
                "id": f"{r['id']}-canvas-{it['id']}",
                "title": it["title"],
                "start": it["due"],
                "end": None,
                "allDay": False,
                "color": r["color"],
                "extendedProps": {
                    "source": r["name"],
                    "tag": r["tag"],
                    "memberId": r["member_id"],
                    "sourceKind": "canvas",
                    "location": "",
                    "description": it["description"],
                    "url": it["url"],
                },
            }
        )
    return out


class SourcePatch(BaseModel):
    name: Optional[str] = None
    color: Optional[str] = None


@router.patch("/api/sources/{source_id}")
def patch_source(source_id: int, body: SourcePatch):
    with closing(db()) as c:
        if body.color is not None:
            if not HEX_RE.fullmatch(body.color):
                raise HTTPException(400, "color must be #rrggbb")
            c.execute("UPDATE sources SET color=? WHERE id=?", (body.color, source_id))
        if body.name is not None and body.name.strip():
            c.execute("UPDATE sources SET name=? WHERE id=?", (body.name.strip(), source_id))
        c.commit()
    return {"ok": True}


# ---------- search index: feed events as rows for /api/search ----------

INDEX_PAST_DAYS = 3 * 365
INDEX_FUTURE_DAYS = 2 * 365
MAX_INDEX_PER_SOURCE = 5000


def _safe_canvas_url(url, base):
    """Only keep links that really point at the Canvas site we synced from."""
    return url if isinstance(url, str) and url.startswith(base + "/") else ""


def _ics_rows(ics_text):
    """Flatten a feed (recurring events expanded within a window) into rows for feed_events."""
    cal = icalendar.Calendar.from_ical(ics_text)
    now = datetime.now()
    lo, hi = now - timedelta(days=INDEX_PAST_DAYS), now + timedelta(days=INDEX_FUTURE_DAYS)
    rows = []
    for ev in recurring_ical_events.of(cal).between(lo, hi):
        if len(rows) >= MAX_INDEX_PER_SOURCE:
            break
        if ev.get("DTSTART") is None:
            continue
        dtstart = ev.get("DTSTART").dt
        dtend = ev.get("DTEND").dt if ev.get("DTEND") else None
        is_day = not isinstance(dtstart, datetime)
        if dtend is None and is_day:
            dtend = dtstart + timedelta(days=1)
        rows.append(
            (
                str(ev.get("UID", "")),
                str(ev.get("SUMMARY", "(no title)")),
                str(ev.get("DESCRIPTION", "")),
                str(ev.get("LOCATION", "")),
                _iso(dtstart),
                _iso(dtend),
                int(is_day),
                str(ev.get("URL", "")),
            )
        )
    return rows


def _try_reindex(source_id, make_rows):
    """Replace this source's rows in feed_events. Never lets an indexing problem break a sync."""
    try:
        rows = make_rows()
        with closing(db()) as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM sources WHERE id=?", (source_id,)).fetchone():
                return
            c.execute("DELETE FROM feed_events WHERE source_id=?", (source_id,))
            c.executemany(
                "INSERT INTO feed_events (source_id,uid,title,description,location,start,end,all_day,url) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                [(source_id, *r) for r in rows],
            )
            c.commit()
    except Exception:
        pass
