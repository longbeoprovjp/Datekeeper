"""Food recognition from photos. The endpoint is tested with a stand-in model; the real model only if installed."""
from io import BytesIO

import pytest

from app import recognize, scanning


def png():
    Image = pytest.importorskip("PIL.Image")
    buf = BytesIO()
    Image.new("RGB", (64, 64), (230, 200, 40)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture()
def fake_model(monkeypatch):
    seen = {}

    def fake(img, extra_names=(), top=5):
        seen["extra"] = dict(extra_names)
        return [{"name": "Bananas", "category": "Produce", "score": 0.8}, {"name": "Mango", "category": "Produce", "score": 0.1}]

    monkeypatch.setattr(recognize, "available", lambda: True)
    monkeypatch.setattr(recognize, "recognise", fake)
    return seen


def test_matches_come_with_durations_to_prefill(client, fake_model):
    client.post("/api/food", json={"name": "Bananas", "category": "Produce", "place": "Pantry", "shelf_days": 5})
    r = client.post("/api/food/recognize", files={"file": ("p.png", png(), "image/png")})
    assert r.status_code == 200, r.text
    first, second = r.json()["matches"]
    assert first["name"] == "Bananas" and first["suggest"]["shelf_days"] == 5 and first["suggest"]["place"] == "Pantry"
    assert second["suggest"]["basis"] in ("type", "guess")


def test_your_own_foods_are_candidates_but_not_barcoded_ones(client, fake_model):
    client.post("/api/food", json={"name": "Bún bò", "category": "Leftovers", "shelf_days": 3})
    client.post("/api/food", json={"name": "Nutella", "category": "Pantry", "shelf_days": 90, "barcode": "3017624010701"})
    client.post("/api/food/recognize", files={"file": ("p.png", png(), "image/png")})
    assert fake_model["extra"] == {"Bún bò": "Leftovers"}


def test_not_installed(client, monkeypatch):
    monkeypatch.setattr(recognize, "available", lambda: False)
    assert client.get("/api/food/recognize").json() == {"available": False}
    assert client.post("/api/food/recognize", files={"file": ("p.png", b"\x89PNG\r\n\x1a\n", "image/png")}).status_code == 503


def test_rejects_non_pictures(client, fake_model):
    pytest.importorskip("PIL")
    assert client.post("/api/food/recognize", files={"file": ("x.png", b"hello", "image/png")}).status_code == 400


@pytest.mark.skipif(not recognize.available(), reason="model not installed (scripts/get_models.py)")
def test_real_model_answers():
    Image = pytest.importorskip("PIL.Image")
    out = recognize.recognise(Image.new("RGB", (300, 200), (250, 220, 60)), {"Bún bò": "Leftovers"})
    assert len(out) == 5 and all(0 <= m["score"] <= 1 for m in out)
    assert out[0]["score"] >= out[-1]["score"]
    assert scanning.TYPE_DAYS.keys() >= {m["category"] for m in out} | {"Leftovers"}
