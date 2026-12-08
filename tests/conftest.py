import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import auth, main, store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """The real app on a brand-new, empty database for every test (your own data is never touched).

    The client is deliberately not used as a context manager, so the background feed-sync loop doesn't start."""
    monkeypatch.setattr(store, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(store, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth, "_failed", {})   # wrong-password counts start fresh
    store.init_db()
    return TestClient(main.app)


@pytest.fixture()
def add_source(client):
    """Insert a feed straight into the database (so tests never need the network)."""

    def _add(name="Feed", kind="ics", ics=None, items=None, tag=None, member_id=None, color="#3366cc", url="https://example.test/f.ics"):
        with closing(store.db()) as c:
            cur = c.execute(
                "INSERT INTO sources (name,url,color,kind,ics,items,tag,member_id) VALUES (?,?,?,?,?,?,?,?)",
                (name, url, color, kind, ics, json.dumps(items) if items is not None else None, tag, member_id),
            )
            c.commit()
            return cur.lastrowid

    return _add


@pytest.fixture()
def member(client):
    def _add(name):
        r = client.post("/api/members", json={"name": name})
        assert r.status_code == 200, r.text
        return r.json()["id"]

    return _add
