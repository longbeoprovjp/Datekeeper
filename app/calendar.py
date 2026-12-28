"""What the calendar shows: all events in a range, search, the .ics export, the home dashboard summary."""

import re
import secrets
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from datetime import time as dtime
from typing import Optional

import icalendar
import recurring_ical_events
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from app.events import ALL_DAY_REMIND_AT, _local_event, _naive, _occurrences, _repeat_days, _skips
from app.feeds import _canvas_events
from app.food import _food_pct, _food_view
from app.members import _visible
from app.store import db, get_settings, set_setting
from app.util import _iso, _norm


router = APIRouter()

# ---------- your events as an .ics file (for Google Calendar, a phone calendar, a backup) ----------

def _feed_key():
    """A random key that lets a calendar app subscribe to the .ics link even when a password is set."""
    key = get_settings().get("feed_key")
    if not key:
        key = secrets.token_urlsafe(24)
        set_setting("feed_key", key)
    return key


@router.get("/api/export/link")
def export_link():
    return {"path": f"/api/export/events.ics?key={_feed_key()}"}


@router.post("/api/export/link/reset")
def reset_export_link():
    set_setting("feed_key", secrets.token_urlsafe(24))
    return export_link()


PRIORITY_ICS = {"high": 1, "low": 9}   # iCalendar's scale: 1 most important, 9 least, 0 not set


@router.get("/api/export/events.ics")
def export_ics(member: Optional[int] = None, download: bool = False, key: str = ""):
    cal = icalendar.Calendar()
    cal.add("prodid", "-//Datekeeper//EN")
    cal.add("version", "2.0")
    cal.add("x-wr-calname", "Datekeeper")
    stamp = datetime.now(timezone.utc)
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM local_events ORDER BY start").fetchall()
    for r in rows:
        if not _visible(r["member_id"], r["tag"], member, None):
            continue
        ev = icalendar.Event()
        ev.add("uid", f"local-{r['id']}@home-calendar")   # the old name, kept: a new id would duplicate subscribed events
        ev.add("dtstamp", stamp)
        ev.add("summary", r["title"])
        if r["description"]:
            ev.add("description", r["description"])
        if r["tag"]:
            ev.add("categories", [r["tag"]])
        if r["priority"] in PRIORITY_ICS:
            ev.add("priority", PRIORITY_ICS[r["priority"]])
        first = _naive(r["start"])
        end = _naive(r["end"]) if r["end"] else None
        days = _repeat_days(r) if r["repeat"] else []
        if days and first.weekday() not in days:
            # other calendars count DTSTART as a time even off the chosen days: start on the first chosen day
            shift = timedelta(days=min((x - first.weekday()) % 7 for x in days))
            first, end = first + shift, (end + shift if end else None)
        if r["all_day"]:
            ev.add("dtstart", first.date())
            ev.add("dtend", end.date() if end else first.date() + timedelta(days=1))
        else:
            ev.add("dtstart", first)   # "floating" local time, like the app itself
            if end:
                ev.add("dtend", end)
        if r["repeat"]:
            rule = {"freq": r["repeat"].upper()}
            if days:
                rule["byday"] = [("MO", "TU", "WE", "TH", "FR", "SA", "SU")[x] for x in days]
            if r["repeat_until"]:
                last = date.fromisoformat(r["repeat_until"])
                rule["until"] = last if r["all_day"] else datetime.combine(last, dtime(23, 59, 59))
            ev.add("rrule", rule)
            for day in sorted(_skips(r)):
                d = date.fromisoformat(day)
                ev.add("exdate", d if r["all_day"] else datetime.combine(d, first.time()))
        if r["remind"] is not None:
            alarm = icalendar.Alarm()
            alarm.add("action", "DISPLAY")
            alarm.add("description", r["title"])
            before = timedelta(minutes=r["remind"])
            if r["all_day"]:
                before -= timedelta(hours=ALL_DAY_REMIND_AT.hour, minutes=ALL_DAY_REMIND_AT.minute)
            alarm.add("trigger", -before)
            ev.add_component(alarm)
        cal.add_component(ev)
    headers = {"Cache-Control": "no-cache"}
    if download:
        headers["Content-Disposition"] = 'attachment; filename="datekeeper.ics"'
    return Response(cal.to_ical(), media_type="text/calendar; charset=utf-8", headers=headers)


# ---------- search ----------

def _local(s):
    """An ISO time as this server's local time, without its zone (Canvas sends UTC)."""
    if isinstance(s, str) and s.endswith("Z"):
        s = s[:-1] + "+00:00"
    d = datetime.fromisoformat(s)
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def _sort_dt(s):
    try:
        return _local(s)
    except (ValueError, TypeError):
        return datetime.min


@router.get("/api/search")
def search(q: str = "", by: str = "keyword", member: Optional[int] = None, limit: int = 60):
    q = q.strip()[:100]
    if not q:
        return []
    limit = max(1, min(limit, 200))
    needle = _norm(q)
    words = re.findall(r"\w+", needle)
    tag_mode = by == "tag"

    def hit(tag, *texts):
        if tag_mode:
            return needle in _norm(tag)
        if not words:
            return False
        # every typed word must be the start of some word in the event (so "me" finds "Mẹ", not "Homework")
        tokens = re.findall(r"\w+", _norm(" ".join([tag or "", *texts])))
        return all(any(t.startswith(w) for t in tokens) for w in words)

    out = []
    with closing(db()) as c:
        now = datetime.now()
        for r in c.execute("SELECT * FROM local_events"):
            if _visible(r["member_id"], r["tag"], member, None) and hit(r["tag"], r["title"], r["description"]):
                when = next(_occurrences(r, now, now + timedelta(days=3 * 366), limit=500), None) if r["repeat"] else None
                if when is None and r["repeat"]:   # finished repeating: show the last time it happened
                    times = list(_occurrences(r, _naive(r["start"]), now))
                    when = times[-1] if times else None
                if when:
                    out.append(_local_event(r, *when))
                else:
                    first = _naive(r["start"])
                    out.append(_local_event(r, first, _naive(r["end"]) if r["end"] else first))
        rows = c.execute(
            "SELECT f.id AS fid, f.title, f.description, f.location, f.start, f.end, f.all_day, f.url, "
            "s.name AS sname, s.color AS scolor, s.kind AS skind, s.tag AS stag, s.member_id AS smember "
            "FROM feed_events f JOIN sources s ON s.id = f.source_id"
        )
        for r in rows:
            if _visible(r["smember"], r["stag"], member, None) and hit(
                r["stag"], r["title"], r["description"], r["location"], r["sname"]
            ):
                out.append(
                    {
                        "id": f"feed-{r['fid']}",
                        "title": r["title"],
                        "start": r["start"],
                        "end": r["end"],
                        "allDay": bool(r["all_day"]),
                        "color": r["scolor"],
                        "extendedProps": {
                            "source": r["sname"],
                            "sourceKind": r["skind"],
                            "tag": r["stag"],
                            "memberId": r["smember"],
                            "location": r["location"],
                            "description": r["description"],
                            "url": r["url"],
                        },
                    }
                )
    now = datetime.now()
    upcoming = sorted((e for e in out if _sort_dt(e["start"]) >= now), key=lambda e: _sort_dt(e["start"]))
    past = sorted((e for e in out if _sort_dt(e["start"]) < now), key=lambda e: _sort_dt(e["start"]), reverse=True)
    return (upcoming + past)[:limit]


@router.get("/api/events")
def events(
    start: str,
    end: str,
    member: Optional[int] = None,
    tag: Optional[str] = None,
    kind: Optional[str] = None,  # "local" (user added), "api" (Canvas) or "url" (feed links)
    source: Optional[int] = None,  # one specific feed/API id
):
    def parse(s):
        return datetime.fromisoformat(s.replace("Z", "+00:00")).replace(tzinfo=None)

    try:
        s, e = parse(start), parse(end)
    except ValueError:
        raise HTTPException(400, "bad start/end")
    out = []
    with closing(db()) as c:
        rows = c.execute(
            "SELECT id,name,color,ics,kind,items,tag,member_id FROM sources "
            "WHERE ics IS NOT NULL OR items IS NOT NULL"
        ).fetchall()
    for r in rows:
        if not _visible(r["member_id"], r["tag"], member, tag):
            continue
        if kind == "local" or (kind == "api" and r["kind"] != "canvas") or (kind == "url" and r["kind"] != "ics"):
            continue
        if source is not None and r["id"] != source:
            continue
        if r["kind"] == "canvas":
            out.extend(_canvas_events(r, s, e))
            continue
        try:
            cal = icalendar.Calendar.from_ical(r["ics"])
            for ev in recurring_ical_events.of(cal).between(s, e):
                dtstart = ev.get("DTSTART").dt
                dtend = ev.get("DTEND").dt if ev.get("DTEND") else None
                if dtend is None and isinstance(dtstart, date) and not isinstance(dtstart, datetime):
                    dtend = dtstart + timedelta(days=1)
                out.append(
                    {
                        "id": f"{r['id']}-{ev.get('UID')}-{_iso(dtstart)}",
                        "title": str(ev.get("SUMMARY", "(no title)")),
                        "start": _iso(dtstart),
                        "end": _iso(dtend),
                        "allDay": not isinstance(dtstart, datetime),
                        "color": r["color"],
                        "extendedProps": {
                            "source": r["name"],
                            "tag": r["tag"],
                            "memberId": r["member_id"],
                            "sourceKind": "ics",
                            "location": str(ev.get("LOCATION", "")),
                            "description": str(ev.get("DESCRIPTION", "")),
                            "url": str(ev.get("URL", "")),
                        },
                    }
                )
        except Exception:
            continue
    with closing(db()) as c:
        local_rows = c.execute("SELECT * FROM local_events").fetchall()
    for r in local_rows:
        if kind in ("api", "url") or source is not None:
            continue
        if not _visible(r["member_id"], r["tag"], member, tag):
            continue
        try:
            for ls, le in _occurrences(r, s - timedelta(days=1), e + timedelta(days=1)):
                out.append(_local_event(r, ls, le))
        except ValueError:
            continue
    return out


# ---------- home dashboard summary ----------

def _week(today):
    """Monday to Sunday of this week: per day how many events, the colors of the first three (for dots) and the
    first five events (title, time or "" for all day, color; shown when hovering a day on the home dashboard).
    All-day events count on every day they cover; timed events on the day they start."""
    monday = today - timedelta(days=today.weekday())
    days = {monday + timedelta(days=i): [] for i in range(7)}
    start = datetime.combine(monday, dtime(0, 0))
    seen = set()
    for ev in events(start=start.isoformat(), end=(start + timedelta(days=7)).isoformat()):
        try:
            st = _local(ev["start"])
            en = _local(ev["end"]) if ev.get("end") else None
        except (TypeError, ValueError):
            continue
        if (ev["title"], ev["start"]) in seen:
            continue
        seen.add((ev["title"], ev["start"]))
        last = (en.date() - timedelta(days=1)) if ev.get("allDay") and en and en.date() > st.date() else st.date()
        d = st.date()
        while d <= last:
            if d in days:
                days[d].append((st, ev.get("color"), ev["title"], bool(ev.get("allDay")),
                                (ev.get("extendedProps") or {}).get("priority") or "normal"))
            d += timedelta(days=1)
    out = []
    for d, evs in days.items():
        evs = sorted(evs, key=lambda x: (x[0], x[2].casefold()))
        out.append({"date": d.isoformat(), "day": d.strftime("%a"), "num": d.day, "today": d == today,
                    "count": len(evs), "colors": [c or "" for _, c, _, _, _ in evs[:3]],
                    "events": [{"title": t, "time": "" if all_day else st.strftime("%I:%M %p").lstrip("0"), "color": c or "",
                                "priority": pr}
                               for st, c, t, all_day, pr in evs[:5]]})
    return out


@router.get("/api/dashboard")
def dashboard_summary(events_n: int = 3, food_n: int = 3, days: int = 60):
    """What the home dashboard shows: the next few urgent events from now and the food closest to expiring.
    Normal and routine events stay off Coming up (the week strip still has every event)."""
    events_n, food_n, days = max(0, min(events_n, 20)), max(0, min(food_n, 20)), max(1, min(days, 366))
    now = datetime.now().replace(microsecond=0)
    today = now.date()
    start = datetime.combine(today, dtime(0, 0))
    upcoming = []
    for ev in events(start=start.isoformat(), end=(start + timedelta(days=days)).isoformat()):
        try:
            st = _local(ev["start"])
            en = _local(ev["end"]) if ev.get("end") else None
        except (TypeError, ValueError):
            continue
        if ev.get("allDay"):
            last_day = (en.date() - timedelta(days=1)) if en and en.date() > st.date() else st.date()
            if last_day < today:
                continue
        elif (en or st) < now:
            continue
        props = ev.get("extendedProps") or {}
        priority = props.get("priority") or "normal"
        if priority != "high":
            continue
        begins = today.isoformat() if ev.get("allDay") and st.date() < today else ev["start"]   # already running: "today", not "3 days ago"
        upcoming.append({"title": ev["title"], "start": begins, "allDay": bool(ev.get("allDay")),
                         "source": props.get("source"), "color": ev.get("color"), "priority": priority,
                         "sort": st})
    upcoming.sort(key=lambda e: (e["sort"], e["title"].casefold()))
    seen, next_events = set(), []
    for e in upcoming:
        if len(next_events) >= events_n:
            break
        k = (e["title"], e["start"])
        if k in seen:
            continue
        seen.add(k)
        e.pop("sort")
        next_events.append(e)
    pct = _food_pct()
    with closing(db()) as c:
        rows = c.execute("SELECT * FROM foods WHERE status='active'").fetchall()
    foods = sorted((_food_view(r, today, pct) for r in rows), key=lambda v: (v["days_left"], v["name"].casefold()))
    return {
        "now": now.isoformat(),
        "events": next_events,
        "week": _week(today),
        "food": [{"name": v["name"], "place": v["place"], "expires": v["effective_expires"],
                  "days_left": v["days_left"], "state": v["state"]} for v in foods[:food_n]],
    }
