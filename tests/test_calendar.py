import base64
from datetime import date, datetime, timedelta, timezone

import pytest

from app import feeds
from tests.helpers import d


def ics(days_ahead=2):
    """A feed with a weekly class (3 occurrences) and an all-day item, dated relative to today."""
    first = (datetime.now(timezone.utc) + timedelta(days=days_ahead)).replace(hour=14, minute=0, second=0, microsecond=0)
    allday = (date.today() + timedelta(days=5)).strftime("%Y%m%d")
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//t//EN\r\n"
        f"BEGIN:VEVENT\r\nUID:a1\r\nDTSTART:{first:%Y%m%dT%H%M%SZ}\r\nDTEND:{first + timedelta(hours=1):%Y%m%dT%H%M%SZ}\r\n"
        "RRULE:FREQ=WEEKLY;COUNT=3\r\nSUMMARY:Weekly class\r\nEND:VEVENT\r\n"
        f"BEGIN:VEVENT\r\nUID:a2\r\nDTSTART;VALUE=DATE:{allday}\r\nSUMMARY:Assignment due\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


def events(client, query=""):
    r = client.get(f"/api/events?start={d(-1)}T00:00:00Z&end={d(40)}T00:00:00Z{query}")
    assert r.status_code == 200, r.text
    return r.json()


def titles(client, query=""):
    return sorted(e["title"] for e in events(client, query))


def make_event(client, **kw):
    r = client.post("/api/local-events", json={"title": "Dentist", "start": f"{d(3)}T14:30", **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------- your own events ----------

def test_create_edit_delete_an_event(client):
    eid = make_event(client, end=f"{d(3)}T15:30", description="bring card", tag="  Health ")
    (ev,) = events(client)
    assert ev["title"] == "Dentist" and ev["allDay"] is False
    assert ev["extendedProps"]["tag"] == "Health"                          # tags are trimmed
    assert (ev["start"], ev["end"]) == (f"{d(3)}T14:30", f"{d(3)}T15:30")
    r = client.put(f"/api/local-events/{eid}", json={"title": "Moved", "start": f"{d(4)}T09:00"})
    assert r.status_code == 200 and titles(client) == ["Moved"]
    client.delete(f"/api/local-events/{eid}")
    assert events(client) == []
    assert client.put(f"/api/local-events/{eid}", json={"title": "x", "start": f"{d(4)}T09:00"}).status_code == 404


def test_bulk_delete_removes_only_the_chosen_events(client, add_source):
    a, b, keep = make_event(client, title="A"), make_event(client, title="B"), make_event(client, title="Keep")
    add_source(name="Feed", ics=ics())
    before = {e["title"] for e in events(client)}
    r = client.post("/api/local-events/delete", json={"ids": [a, b, b, 99999]})   # repeats and unknown ids are fine
    assert r.status_code == 200 and r.json() == {"deleted": 2}
    assert {e["title"] for e in events(client)} == before - {"A", "B"}                 # feed events untouched
    assert "Keep" in titles(client)


@pytest.mark.parametrize("body", [{"ids": []}, {"ids": list(range(1001))}, {"ids": ["x"]}, {}])
def test_bulk_delete_rejects_bad_requests(client, body):
    assert client.post("/api/local-events/delete", json=body).status_code in (400, 422)


def test_all_day_events_have_no_end_or_time(client):
    make_event(client, title="Birthday", start=d(6), all_day=True)
    (ev,) = events(client)
    assert (ev["allDay"], ev["start"], ev["end"]) == (True, d(6), None)


@pytest.mark.parametrize(
    "body",
    [
        {"title": "  ", "start": "2026-11-10T10:00"},
        {"title": "x", "start": "2026-11-10T10:00", "end": "2026-11-10T09:00"},   # ends before it starts
        {"title": "x", "start": "garbage"},
        {"title": "x", "start": "2026-11-10T10:00", "member_id": 9999},
    ],
)
def test_invalid_events_are_rejected(client, body):
    assert client.post("/api/local-events", json=body).status_code == 400


# ---------- events from feeds ----------

def test_feed_events_expand_recurrences_and_all_day_items(client, add_source):
    add_source("School", ics=ics())
    evs = events(client)
    assert sorted(e["title"] for e in evs) == ["Assignment due", "Weekly class", "Weekly class", "Weekly class"]
    assert next(e for e in evs if e["title"] == "Assignment due")["allDay"] is True


def test_canvas_events_carry_a_link_and_status(client, add_source):
    due = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    add_source("Canvas", kind="canvas", items=[
        {"id": "1-2", "title": "[CSE] Homework 1", "due": due, "description": "Course\nSubmitted", "url": "https://school.test/courses/1/assignments/2"}
    ])
    (ev,) = events(client)
    assert ev["title"] == "[CSE] Homework 1"
    assert ev["extendedProps"]["url"].endswith("/assignments/2") and ev["extendedProps"]["sourceKind"] == "canvas"


def test_canvas_links_must_point_at_the_canvas_site():
    base = "https://school.test"
    assert feeds._safe_canvas_url("https://school.test/courses/1", base) == "https://school.test/courses/1"
    assert feeds._safe_canvas_url("https://evil.test/x", base) == ""
    assert feeds._safe_canvas_url("javascript:alert(1)", base) == ""
    assert feeds._safe_canvas_url(None, base) == ""


# ---------- filters ----------

def test_filter_by_kind_source_tag_and_owner(client, add_source, member):
    am, bu = member("Am"), member("Bussy")
    url_a = add_source("Google", ics=ics(), tag="School")
    add_source("Canvas", kind="canvas", items=[{"id": "1", "title": "HW", "due": (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"), "description": "", "url": ""}])
    make_event(client, title="Mine", tag="Health", member_id=am)
    make_event(client, title="Everyone's")
    assert titles(client, "&kind=local") == ["Everyone's", "Mine"]
    assert titles(client, "&kind=api") == ["HW"]
    assert "Weekly class" in titles(client, "&kind=url") and "HW" not in titles(client, "&kind=url")
    assert titles(client, f"&source={url_a}")[0] in ("Assignment due", "Weekly class")
    assert titles(client, "&kind=local&tag=health") == ["Mine"]            # tags are case-insensitive
    assert titles(client, f"&kind=local&member={bu}") == ["Everyone's"]    # Bussy doesn't see Am's, does see shared
    assert titles(client, f"&kind=local&member={am}") == ["Everyone's", "Mine"]


def test_tag_lists(client, add_source):
    make_event(client, tag="Health")
    make_event(client, tag="health")                                       # same tag, different capitals
    add_source("Feed", ics=ics(), tag="School")
    assert client.get("/api/tags?scope=local").json() == ["Health"]
    assert client.get("/api/tags").json() == ["Health", "School"]


# ---------- feeds (adding and removing) ----------

@pytest.fixture()
def no_network(monkeypatch):
    async def nothing(source_id):
        return None
    monkeypatch.setattr(feeds, "sync_source", nothing)


@pytest.mark.parametrize(
    "body",
    [
        {"name": "x", "url": "ftp://x/y.ics"},
        {"name": "x", "url": "https://x/y.ics", "color": "red"},
        {"name": "x", "url": "https://x/y.ics", "kind": "weird"},
        {"name": "x", "url": "http://school.test", "kind": "canvas", "token": "t"},    # Canvas must be https
        {"name": "x", "url": "https://school.test", "kind": "canvas"},                  # ... and needs a token
        {"name": "x", "url": "https://x/y.ics", "member_id": 9999},
    ],
)
def test_invalid_feeds_are_rejected(client, no_network, body):
    assert client.post("/api/sources", json=body).status_code == 400


def test_canvas_address_is_reduced_to_its_origin_and_the_token_is_never_returned(client, no_network):
    r = client.post("/api/sources", json={"name": "Canvas", "url": "https://user:pw@school.test/some/path?x=1", "kind": "canvas", "token": "SECRET"})
    assert r.status_code == 200
    (src,) = client.get("/api/sources").json()
    assert src["url"] == "https://school.test" and "token" not in src
    assert "SECRET" not in client.get("/api/sources").text


def test_removing_a_feed_removes_its_events_and_search_index(client, add_source):
    sid = add_source("Feed", ics=ics())
    feeds._try_reindex(sid, lambda: feeds._ics_rows(ics()))
    assert client.get("/api/search?q=weekly").json()
    client.delete(f"/api/sources/{sid}")
    assert events(client) == [] and client.get("/api/search?q=weekly").json() == []


def test_feed_color_can_be_changed(client, add_source):
    sid = add_source("Feed", ics=ics())
    assert client.patch(f"/api/sources/{sid}", json={"color": "#112233"}).status_code == 200
    assert client.get("/api/sources").json()[0]["color"] == "#112233"
    assert client.patch(f"/api/sources/{sid}", json={"color": "nope"}).status_code == 400


# ---------- search ----------

def test_search_keywords_tags_and_word_starts(client, add_source):
    sid = add_source("Google", ics=ics(), tag="School")
    feeds._try_reindex(sid, lambda: feeds._ics_rows(ics()))
    make_event(client, title="Sinh nhật Mẹ", tag="Gia đình")
    search = lambda q, by="keyword": [e["title"] for e in client.get("/api/search", params={"q": q, "by": by}).json()]
    assert search("weekly") == ["Weekly class"] * 3
    assert search("class weekly") == ["Weekly class"] * 3                  # any order
    assert search("eekly") == []                                           # word starts only
    assert search("sinh nhat me") == ["Sinh nhật Mẹ"]                      # accents ignored
    assert search("Mẹ") == ["Sinh nhật Mẹ"]
    assert search("gia dinh", "tag") == ["Sinh nhật Mẹ"]
    assert search("sch", "tag") and set(search("sch", "tag")) <= {"Weekly class", "Assignment due"}
    assert search("") == []
