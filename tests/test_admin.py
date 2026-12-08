import base64

import pytest

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


# ---------- accounts ----------

def test_add_rename_and_delete_accounts(client):
    am = client.post("/api/members", json={"name": "Am"}).json()["id"]
    assert client.post("/api/members", json={"name": "am"}).status_code == 400          # same name, other capitals
    assert client.post("/api/members", json={"name": "  "}).status_code == 400
    bu = client.post("/api/members", json={"name": "Bussy"}).json()["id"]
    assert client.patch(f"/api/members/{am}", json={"name": "Amy"}).json()["name"] == "Amy"
    assert client.patch(f"/api/members/{am}", json={"name": "bussy"}).status_code == 400  # taken by someone else
    assert client.patch(f"/api/members/{am}", json={"name": "AMY"}).status_code == 200    # may change own capitals
    assert client.patch("/api/members/9999", json={"name": "x"}).status_code == 404
    assert [m["name"] for m in client.get("/api/members").json()] == ["AMY", "Bussy"]
    client.delete(f"/api/members/{bu}")
    assert [m["name"] for m in client.get("/api/members").json()] == ["AMY"]


def test_deleting_an_account_keeps_their_events_and_feeds_as_everyones(client, add_source, member):
    am = member("Am")
    eid = client.post("/api/local-events", json={"title": "Mine", "start": "2099-01-01T10:00", "member_id": am}).json()["id"]
    sid = add_source("Feed", ics="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n", member_id=am)
    client.delete(f"/api/members/{am}")
    assert client.get("/api/sources").json()[0]["member_id"] is None
    found = client.get("/api/search", params={"q": "mine"}).json()
    assert found and found[0]["extendedProps"]["memberId"] is None


# ---------- settings ----------

def test_settings_defaults_and_validation(client):
    s = client.get("/api/settings").json()
    assert s["accent"] == "#e88426" and s["theme"] == "auto" and s["food_alarm_time"] == "06:00"
    assert client.put("/api/settings", json={"accent": "#ABCDEF"}).json()["accent"] == "#abcdef"
    assert client.put("/api/settings", json={"accent": "red;x"}).status_code == 400
    assert client.put("/api/settings", json={"theme": "purple"}).status_code == 400
    assert client.put("/api/settings", json={"theme": "dark"}).json()["theme"] == "dark"
    assert client.put("/api/settings", json={"panel_opacity": 5}).json()["panel_opacity"] == "1.0"   # clamped
    assert client.put("/api/settings", json={"panel_opacity": 0}).json()["panel_opacity"] == "0.3"


# ---------- background picture ----------

def upload(client, data, content_type):
    return client.post("/api/background", files={"file": ("bg", data, content_type)})


def test_background_accepts_real_images_and_can_be_removed(client):
    assert client.get("/api/background").status_code == 404
    r = upload(client, PNG, "image/png")
    assert r.status_code == 200 and r.json()["bg"].startswith("png-")
    got = client.get("/api/background")
    assert got.status_code == 200 and got.content == PNG
    assert got.headers["x-content-type-options"] == "nosniff"
    assert client.delete("/api/background").json()["bg"] == ""
    assert client.get("/api/background").status_code == 404


@pytest.mark.parametrize(
    "data, content_type",
    [
        (b"<svg onload=alert(1)>", "image/svg+xml"),         # SVG can carry scripts
        (b"<svg onload=alert(1)>", "image/png"),             # claims to be a PNG but isn't
        (b"just text", "text/plain"),
        (PNG + b"0" * (10 * 1024 * 1024), "image/png"),      # over the 10 MB limit
    ],
)
def test_background_rejects_unsafe_or_oversized_files(client, data, content_type):
    assert upload(client, data, content_type).status_code in (400, 413)
    assert client.get("/api/background").status_code == 404
