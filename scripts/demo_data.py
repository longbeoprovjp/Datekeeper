#!/usr/bin/env python3
"""Fill an EMPTY Datekeeper with made-up events and food, for screenshots. Never point it at your real one.

    DB_PATH=/tmp/demo/calendar.db .venv/bin/uvicorn app.main:app --port 8811 &
    python3 scripts/demo_data.py http://127.0.0.1:8811

Dates are relative to today, so the month view always looks lived in.
"""
import datetime as dt
import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8811").rstrip("/")
TODAY = dt.date.today()
MONDAY = TODAY - dt.timedelta(days=TODAY.weekday())


def post(path, body):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        sys.exit(f"{path} {body}: {e.code} {e.read().decode()}")


def day(offset):   # days from this week's Monday
    return MONDAY + dt.timedelta(days=offset)


def event(title, offset, start=None, minutes=60, tag=None, **more):
    d = day(offset)
    if start is None:
        body = {"title": title, "start": d.isoformat(), "all_day": True}
    else:
        s = dt.datetime.combine(d, dt.time.fromisoformat(start))
        body = {"title": title, "start": s.isoformat(timespec="minutes"),
                "end": (s + dt.timedelta(minutes=minutes)).isoformat(timespec="minutes")}
    post("/api/local-events", body | {"tag": tag} | more)


def main():
    first = TODAY.replace(day=1) - dt.timedelta(days=7)
    weeks_back = (MONDAY - first).days // 7
    event("Team standup", -7 * weeks_back, "09:00", 30, "Work", repeat="weekly")
    event("Soccer practice", -7 * weeks_back + 1, "17:00", 90, "Sports", repeat="weekly")
    event("Piano lesson", -7 * weeks_back + 3, "16:00", 60, "Music", repeat="weekly")
    for title, off, start, mins, tag in [
        ("Dentist", 2, "09:30", 60, "Health"), ("Date night", 4, "19:00", 180, "Family"),
        ("Grocery run", -1, "10:00", 60, None), ("Book club", 8, "19:00", 120, None),
        ("Parent-teacher night", -6, "18:00", 90, "School"), ("Oil change", -10, "08:00", 60, None),
        ("Vet visit", 9, "11:00", 60, None)]:
        event(title, off, start, mins, tag)
    for title, off, tag in [("Grandma's birthday", 5, "Family"), ("Science fair", -3, "School"),
                            ("Field trip", -12, "School"), ("Swim meet", 12, "Sports"), ("Winter break starts", 4, "School")]:
        event(title, off, None, tag=tag)
    for name, cat, place, days in [
        ("Chicken thighs", "Meat & fish", "Fridge", -1), ("Leftover pho", "Leftovers", "Fridge", 0),
        ("Spinach", "Produce", "Fridge", 1), ("Milk", "Dairy", "Fridge", 2), ("Strawberries", "Produce", "Fridge", 3),
        ("Greek yogurt", "Dairy", "Fridge", 12), ("Eggs", "Dairy", "Fridge", 18), ("Tortillas", "Bakery", "Pantry", 9),
        ("Frozen dumplings", "Frozen", "Freezer", 80), ("Cheddar", "Dairy", "Fridge", 30), ("Salmon", "Meat & fish", "Freezer", 60)]:
        post("/api/food", {"name": name, "category": cat, "place": place,
                           "bought_on": (TODAY - dt.timedelta(days=4)).isoformat(),
                           "expires_on": (TODAY + dt.timedelta(days=days)).isoformat()})
    print("demo data added")


if __name__ == "__main__":
    main()
