"""Events made in the app: repeats, skipped dates, reminders."""

import json
from contextlib import closing
from datetime import date, datetime, timedelta
from datetime import time as dtime
from typing import Optional

from dateutil import rrule
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.members import _visible, check_member, clean_tag
from app.store import db
from app.util import _day


router = APIRouter()

# ---------- events created directly in the app ----------


class LocalEventIn(BaseModel):
    title: str
    description: str = ""
    start: str
    end: Optional[str] = None
    all_day: bool = False
    tag: Optional[str] = None
    member_id: Optional[int] = None
    repeat: Optional[str] = None        # None / "none", daily, weekly, monthly, yearly
    repeat_until: Optional[str] = None  # YYYY-MM-DD, the last day it can happen on
    remind: Optional[int] = None        # minutes before (all-day events: before 09:00 on the day)
    priority: Optional[str] = None      # "low" (routine), "normal" or "high" (urgent)
    repeat_days: Optional[list[int]] = None  # routine only, with weekly: the weekdays it happens on (0 = Monday)


REPEATS = {"daily": rrule.DAILY, "weekly": rrule.WEEKLY, "monthly": rrule.MONTHLY, "yearly": rrule.YEARLY}
MAX_REMIND = 4 * 7 * 24 * 60   # four weeks
ALL_DAY_REMIND_AT = dtime(9, 0)  # "remind me 1 day before" an all-day event means 09:00 the day before
SCOPES = ("all", "this", "following")


def _check_local(ev: LocalEventIn):
    title = ev.title.strip()
    if not title:
        raise HTTPException(400, "Title is required")
    try:
        if ev.all_day:
            first, end = date.fromisoformat(ev.start[:10]), None
            if ev.end:   # the day after the last one, as in iCalendar; the first day itself (or no end) means one day
                after = date.fromisoformat(ev.end[:10])
                if after < first:
                    raise HTTPException(400, "End is before start")
                end = after.isoformat() if after > first + timedelta(days=1) else None
            start = first.isoformat()
        else:
            s = datetime.fromisoformat(ev.start)
            start, end = ev.start, (ev.end or None)
            if end and datetime.fromisoformat(end) < s:
                raise HTTPException(400, "End is before start")
    except (ValueError, TypeError):
        raise HTTPException(400, "Bad date/time")
    repeat = None if ev.repeat in (None, "", "none") else ev.repeat
    if repeat is not None and repeat not in REPEATS:
        raise HTTPException(400, "Repeat must be daily, weekly, monthly or yearly")
    until = None
    if repeat and ev.repeat_until:
        until = _day(ev.repeat_until)
        if until < date.fromisoformat(start[:10]):
            raise HTTPException(400, "It stops repeating before it starts")
        until = until.isoformat()
    if ev.remind is not None and not 0 <= ev.remind <= MAX_REMIND:
        raise HTTPException(400, "A reminder can be at most 4 weeks before")
    priority = None if ev.priority in (None, "", "normal") else ev.priority
    if priority not in (None, "low", "high"):
        raise HTTPException(400, "Priority must be low, normal or high")
    days = sorted(set(ev.repeat_days or []))
    if days:
        if repeat != "weekly":
            raise HTTPException(400, "Days of the week go with a weekly repeat")
        if priority != "low":
            raise HTTPException(400, "Days of the week are for routine events")
        if any(not 0 <= x <= 6 for x in days):
            raise HTTPException(400, "Days of the week are 0 (Monday) to 6 (Sunday)")
    return {"repeat_days": ",".join(map(str, days)) or None, "priority": priority, "title": title, "description": ev.description, "start": start, "end": end, "all_day": int(ev.all_day),
            "tag": clean_tag(ev.tag), "repeat": repeat, "repeat_until": until, "remind": ev.remind}


def _naive(s):
    d = datetime.fromisoformat(s)
    return d.replace(tzinfo=None)


def _skips(r):
    try:
        return set(json.loads(r["skip"] or "[]"))
    except (ValueError, TypeError):
        return set()


def _repeat_days(r):
    """The weekdays a weekly routine happens on (0 = Monday), or [] for the usual "same weekday as it started"."""
    try:
        return [int(x) for x in (r["repeat_days"] or "").split(",") if x != ""]
    except (KeyError, IndexError, ValueError):
        return []


def _occurrences(r, lo, hi, limit=2000):
    """(start, end) of each time one of your events happens that overlaps lo..hi (naive local datetimes).

    An event without an end lasts no time at all; an all-day one lasts its whole day."""
    first = _naive(r["start"])
    length = (_naive(r["end"]) - first) if r["end"] else (timedelta(days=1) if r["all_day"] else timedelta(0))
    if not r["repeat"]:
        if first + length >= lo and first <= hi:
            yield first, first + length
        return
    until = datetime.combine(date.fromisoformat(r["repeat_until"]), dtime.max) if r["repeat_until"] else None
    rule = rrule.rrule(REPEATS[r["repeat"]], dtstart=first, until=until, byweekday=_repeat_days(r) or None)
    skip = _skips(r)
    for n, s in enumerate(rule.xafter(lo - length, inc=True)):
        if s > hi or n >= limit:
            return
        if s.date().isoformat() not in skip:
            yield s, s + length


def _fmt(dt, all_day, like):
    """An occurrence's start in the same shape the event was saved in."""
    if all_day:
        return dt.date().isoformat()
    return dt.isoformat(timespec="seconds" if len(like) > 16 else "minutes")


def _local_event(r, s, e):
    repeats = bool(r["repeat"])
    day = s.date().isoformat()
    return {
        "id": f"local-{r['id']}" + (f"-{day}" if repeats else ""),
        "title": r["title"],
        "start": _fmt(s, r["all_day"], r["start"]) if repeats else r["start"],
        "end": (_fmt(e, r["all_day"], r["end"]) if repeats else r["end"]) if r["end"] else None,
        "allDay": bool(r["all_day"]),
        "color": None,  # front end uses the tag's (or the accent) colour
        "extendedProps": {
            "source": "My events",
            "sourceKind": "local",
            "tag": r["tag"],
            "memberId": r["member_id"],
            "description": r["description"],
            "local": True,
            "localId": r["id"],
            "repeat": r["repeat"],
            "repeatUntil": r["repeat_until"],
            "repeatDays": _repeat_days(r),
            "remind": r["remind"],
            "priority": r["priority"] or "normal",
            "occurrence": day,
            "seriesStart": r["start"],
        },
    }


def _insert_local(c, d, member, skip=None):
    cur = c.execute(
        "INSERT INTO local_events (title,description,start,end,all_day,tag,member_id,repeat,repeat_until,skip,remind,priority,"
        "repeat_days) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (d["title"], d["description"], d["start"], d["end"], d["all_day"], d["tag"], member, d["repeat"],
         d["repeat_until"], json.dumps(sorted(skip)) if skip else None, d["remind"], d["priority"], d["repeat_days"]),
    )
    return cur.lastrowid


def _local_row(c, event_id):
    r = c.execute("SELECT * FROM local_events WHERE id=?", (event_id,)).fetchone()
    if not r:
        raise HTTPException(404, "no such event")
    return r


def _scope(r, scope, occurrence):
    """Which part of a repeating event a change is for. Returns (scope, the occurrence's day)."""
    if scope not in SCOPES:
        raise HTTPException(400, "scope must be all, this or following")
    if not r["repeat"]:
        return "all", None
    day = _day(occurrence) if occurrence else None
    if scope == "all":
        return "all", day   # the day (if given) is the time it was edited from, to move the series with it
    if day is None:
        raise HTTPException(400, "Say which time it happens (occurrence=YYYY-MM-DD)")
    first = date.fromisoformat(r["start"][:10])
    if day < first:
        raise HTTPException(400, "That's before the event starts")
    if r["repeat_until"] and day > date.fromisoformat(r["repeat_until"]):
        raise HTTPException(400, "That's after the event ended")
    if scope == "following" and day == first:
        return "all", day   # "this and following" from the very first time = all of them
    return scope, day


@router.post("/api/local-events")
def create_local_event(ev: LocalEventIn):
    d = _check_local(ev)
    with closing(db()) as c:
        new_id = _insert_local(c, d, check_member(c, ev.member_id))
        c.commit()
    return {"id": new_id}


@router.put("/api/local-events/{event_id}")
def update_local_event(event_id: int, ev: LocalEventIn, scope: str = "all", occurrence: Optional[str] = None):
    """Change one of your events. For a repeating one, scope says what to change: "this" one time only, this and
    the "following" times, or "all" of them; occurrence is the day of the time you opened (YYYY-MM-DD)."""
    d = _check_local(ev)
    with closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")   # lock before reading the series so skipped dates aren't lost
        member = check_member(c, ev.member_id)
        r = _local_row(c, event_id)
        scope, day = _scope(r, scope, occurrence)
        new_day = date.fromisoformat(d["start"][:10])
        if scope != "this" and day is not None and new_day != day and d["repeat_days"] and str(new_day.weekday()) not in d["repeat_days"].split(","):
            raise HTTPException(400, f"You moved it to a {new_day:%A}, but {new_day:%A} isn't one of the days it repeats on")
        if scope == "this":
            # take this one time out of the series, and save it on its own
            if day.isoformat() in _skips(r):
                raise HTTPException(409, "That time was already changed or deleted somewhere else. Reload to see it.")
            _add_skip(c, r, day)
            d.update(repeat=None, repeat_until=None, repeat_days=None)
            new_id = _insert_local(c, d, member)
            c.commit()
            return {"ok": True, "id": new_id}
        if scope == "following":
            # the old series stops the day before; the changed one carries on from here
            c.execute("UPDATE local_events SET repeat_until=? WHERE id=?", ((day - timedelta(days=1)).isoformat(), event_id))
            moved = (date.fromisoformat(d["start"][:10]) - day).days
            carry = {(date.fromisoformat(x) + timedelta(days=moved)).isoformat() for x in _skips(r) if x >= day.isoformat()}
            new_id = _insert_local(c, d, member, carry if d["repeat"] else None)
            c.commit()
            return {"ok": True, "id": new_id}
        skip = _skips(r)
        if day is not None and d["repeat"]:
            # edited from one of its times: move the whole series by however far that time was moved
            moved = (date.fromisoformat(d["start"][:10]) - day).days
            start = date.fromisoformat(r["start"][:10]) + timedelta(days=moved)
            new_start = _naive(d["start"]).replace(year=start.year, month=start.month, day=start.day)
            if d["end"]:
                new_end = new_start + (_naive(d["end"]) - _naive(d["start"]))
                d["end"] = _fmt(new_end, d["all_day"], d["end"])
            d["start"] = _fmt(new_start, d["all_day"], d["start"])
            skip = {(date.fromisoformat(x) + timedelta(days=moved)).isoformat() for x in skip}
            if d["repeat_until"] and d["repeat_until"] < d["start"][:10]:
                d["repeat_until"] = d["start"][:10]
        if not d["repeat"]:
            skip = set()
        c.execute(
            "UPDATE local_events SET title=?,description=?,start=?,end=?,all_day=?,tag=?,member_id=?,repeat=?,"
            "repeat_until=?,skip=?,remind=?,priority=?,repeat_days=? WHERE id=?",
            (d["title"], d["description"], d["start"], d["end"], d["all_day"], d["tag"], member, d["repeat"],
             d["repeat_until"], json.dumps(sorted(skip)) if skip else None, d["remind"], d["priority"], d["repeat_days"],
             event_id),
        )
        c.commit()
    return {"ok": True, "id": event_id}


def _add_skip(c, r, day):
    skip = _skips(r) | {day.isoformat()}
    c.execute("UPDATE local_events SET skip=? WHERE id=?", (json.dumps(sorted(skip)), r["id"]))


@router.delete("/api/local-events/{event_id}")
def delete_local_event(event_id: int, scope: str = "all", occurrence: Optional[str] = None):
    """Delete one of your events; for a repeating one, just "this" time, this and the "following" times, or "all"."""
    with closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")   # lock before reading the series so skipped dates aren't lost
        r = c.execute("SELECT * FROM local_events WHERE id=?", (event_id,)).fetchone()
        if r is None:
            return {"ok": True}
        scope, day = _scope(r, scope, occurrence)
        if scope == "this":
            _add_skip(c, r, day)
        elif scope == "following":
            c.execute("UPDATE local_events SET repeat_until=? WHERE id=?", ((day - timedelta(days=1)).isoformat(), event_id))
        else:
            c.execute("DELETE FROM local_events WHERE id=?", (event_id,))
        c.commit()
    return {"ok": True}


class BulkIds(BaseModel):
    ids: list[int]


@router.post("/api/local-events/delete")
def delete_local_events(body: BulkIds):
    """Delete several of your own events at once (all or nothing; a repeating event goes with all its times).
    Feed events can't be deleted here: they would just come back on the next sync."""
    ids = sorted(set(body.ids))
    if not ids:
        raise HTTPException(400, "Pick at least one event")
    if len(ids) > 1000:
        raise HTTPException(400, "That's too many at once (1000 at most)")
    with closing(db()) as c:
        cur = c.execute(f"DELETE FROM local_events WHERE id IN ({','.join('?' * len(ids))})", ids)
        c.commit()
    return {"deleted": cur.rowcount}


# ---------- reminders before your events ----------

def _remind_at(start, all_day, minutes):
    base = datetime.combine(start.date(), ALL_DAY_REMIND_AT) if all_day else start
    return base - timedelta(minutes=minutes)


@router.get("/api/reminders")
def reminders(member: Optional[int] = None):
    """Your events whose reminder time has come and that haven't started too long ago (timed: until they end, or an
    hour after they start; all-day: until the end of the day), minus the ones someone already dismissed."""
    now = datetime.now()
    out = []
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM local_events WHERE remind IS NOT NULL").fetchall()
        seen = {r[0] for r in c.execute("SELECT key FROM reminders_seen")}
    for r in rows:
        if not _visible(r["member_id"], r["tag"], member, None):
            continue
        ahead = timedelta(minutes=r["remind"]) + timedelta(days=1)
        for s, e in _occurrences(r, now - timedelta(days=1), now + ahead):
            until = datetime.combine(s.date(), dtime.max) if r["all_day"] else max(e, s + timedelta(hours=1))
            key = f"{r['id']}@{s.isoformat(timespec='minutes')}"
            if _remind_at(s, r["all_day"], r["remind"]) <= now <= until and key not in seen:
                ev = _local_event(r, s, e)
                ev["key"] = key
                out.append(ev)
    out.sort(key=lambda ev: ev["start"])
    return {"now": now.isoformat(timespec="minutes"), "items": out}


class KeysIn(BaseModel):
    keys: list[str]


@router.post("/api/reminders/dismiss")
def dismiss_reminders(body: KeysIn):
    now = datetime.now()
    with closing(db()) as c:
        c.executemany(
            "INSERT OR IGNORE INTO reminders_seen (key, seen_at) VALUES (?,?)",
            [(k[:80], now.isoformat()) for k in body.keys[:200]],
        )
        c.execute("DELETE FROM reminders_seen WHERE seen_at < ?", ((now - timedelta(days=60)).isoformat(),))
        c.commit()
    return {"ok": True}
