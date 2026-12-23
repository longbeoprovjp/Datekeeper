"""The optional household password."""
import pytest
from fastapi.testclient import TestClient

from app import auth, main


@pytest.fixture()
def locked(client):
    """The app with a password set; `client` stays signed in, a fresh browser is not."""
    assert client.put("/api/auth/password", json={"new": "hunter22"}).status_code == 200
    return client


def stranger():
    return TestClient(main.app)


def test_everything_is_open_until_a_password_is_set(client):
    assert client.get("/api/auth").json() == {"required": False, "signed_in": False, "sessions": None}
    assert client.get("/api/food").status_code == 200
    assert client.get("/login", follow_redirects=False).status_code == 303   # nothing to sign in to


def test_a_password_locks_pages_and_the_api(locked):
    s = stranger()
    assert s.get("/api/food").status_code == 401
    assert s.get("/api/settings").status_code == 401
    assert s.get("/openapi.json").status_code == 401
    r = s.get("/scan", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/scan"
    assert s.get("/login").status_code == 200
    assert s.get("/static/food.js").status_code == 200                 # scripts and icons carry no data
    assert s.get("/api/auth").json() == {"required": True, "signed_in": False, "sessions": None}
    assert locked.get("/api/food").status_code == 200                  # the browser that set it stays signed in


def test_sign_in_and_out(locked):
    s = stranger()
    assert s.post("/api/login", json={"password": "nope"}).status_code == 401
    r = s.post("/api/login", json={"password": "hunter22"})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert s.get("/api/food").status_code == 200
    assert s.get("/api/auth").json()["sessions"] == 2
    s.post("/api/logout")
    assert s.get("/api/food").status_code == 401


def test_the_hash_and_export_key_are_never_sent(locked):
    locked.get("/api/export/link")
    text = locked.get("/api/settings").text
    assert "password_hash" not in text and "scrypt" not in text and "feed_key" not in text


def test_changing_the_password_needs_the_old_one_and_signs_out_others(locked):
    other = stranger()
    other.post("/api/login", json={"password": "hunter22"})
    assert locked.put("/api/auth/password", json={"current": "wrong", "new": "another1"}).status_code == 400
    assert locked.put("/api/auth/password", json={"current": "hunter22", "new": "short"}).status_code == 400
    assert locked.put("/api/auth/password", json={"current": "hunter22", "new": "another1"}).status_code == 200
    assert other.get("/api/food").status_code == 401
    assert locked.get("/api/food").status_code == 200


def test_sign_out_other_browsers(locked):
    other = stranger()
    other.post("/api/login", json={"password": "hunter22"})
    assert locked.post("/api/auth/sign-out-others").json() == {"signed_out": 1}
    assert other.get("/api/food").status_code == 401 and locked.get("/api/food").status_code == 200


def test_turning_the_password_off(locked):
    assert locked.put("/api/auth/password", json={"current": "hunter22", "new": ""}).json()["required"] is False
    assert stranger().get("/api/food").status_code == 200


def test_repeated_wrong_passwords_are_slowed_down(locked, monkeypatch):
    monkeypatch.setattr(auth, "_failed", {})
    s = stranger()
    codes = [s.post("/api/login", json={"password": "x"}).status_code for _ in range(6)]
    assert codes[:5] == [401] * 5 and codes[5] == 429
    assert s.post("/api/login", json={"password": "hunter22"}).status_code == 429   # even the right one, for now


def test_calendar_apps_can_subscribe_with_the_export_key(locked):
    path = locked.get("/api/export/link").json()["path"]
    s = stranger()
    assert s.get(path).status_code == 200
    assert s.get("/api/export/events.ics").status_code == 401
    assert s.get("/api/export/events.ics?key=wrong").status_code == 401
    assert s.get("/api/events?start=2026-01-01&end=2026-02-01&" + path.split("?")[1]).status_code == 401  # only the .ics


def test_listed_tailscale_login_counts_as_signed_in(locked, monkeypatch):
    monkeypatch.setenv("HOME_CALENDAR_TAILSCALE_USERS", "me@example.com")
    s = stranger()
    assert s.get("/api/food", headers={"Tailscale-User-Login": "ME@example.com"}).status_code == 200
    assert s.get("/api/food", headers={"Tailscale-User-Login": "someone@example.com"}).status_code == 401
    monkeypatch.delenv("HOME_CALENDAR_TAILSCALE_USERS")
    assert s.get("/api/food", headers={"Tailscale-User-Login": "me@example.com"}).status_code == 401   # off by default
