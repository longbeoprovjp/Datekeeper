"""Event priority: routine, normal or urgent."""
from tests.helpers import d


def test_priority_is_saved_changed_and_shown(client):
    r = client.post("/api/local-events", json={"title": "Rent", "start": f"{d(2)}T09:00", "priority": "high"})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    ev = client.get(f"/api/events?start={d(0)}&end={d(5)}").json()[0]
    assert ev["extendedProps"]["priority"] == "high"
    r = client.put(f"/api/local-events/{eid}", json={"title": "Rent", "start": f"{d(2)}T09:00", "priority": "normal"})
    assert r.status_code == 200, r.text
    assert client.get(f"/api/events?start={d(0)}&end={d(5)}").json()[0]["extendedProps"]["priority"] == "normal"


def test_no_priority_means_normal_and_bad_values_are_refused(client):
    client.post("/api/local-events", json={"title": "Lunch", "start": f"{d(1)}T12:00"})
    assert client.get(f"/api/events?start={d(0)}&end={d(3)}").json()[0]["extendedProps"]["priority"] == "normal"
    r = client.post("/api/local-events", json={"title": "X", "start": f"{d(1)}T12:00", "priority": "panic"})
    assert r.status_code == 400


def test_export_marks_urgent_and_routine(client):
    client.post("/api/local-events", json={"title": "Rent", "start": f"{d(2)}T09:00", "priority": "high"})
    client.post("/api/local-events", json={"title": "Bins", "start": d(3), "all_day": True, "priority": "low"})
    client.post("/api/local-events", json={"title": "Lunch", "start": f"{d(1)}T12:00"})
    ics = client.get("/api/export/events.ics").text
    assert "PRIORITY:1" in ics and "PRIORITY:9" in ics and ics.count("PRIORITY:") == 2
