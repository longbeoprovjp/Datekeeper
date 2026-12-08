"""Barcode lookup: our own table first, then Open Food Facts (faked here - no test touches the internet)."""
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import scanning, store


@pytest.fixture()
def off(monkeypatch):
    """Replace the Open Food Facts call. Set .products[code] = dict to make a product known; .calls counts lookups."""

    class Fake:
        products = {}
        calls = 0
        fail = False

    async def lookup(code):
        Fake.calls += 1
        if Fake.fail:
            raise httpx.ConnectError("offline")
        return Fake.products.get(code)

    monkeypatch.setattr(scanning, "_off_lookup", lookup)
    return Fake


NUTELLA = {"name": "Nutella", "brand": "Ferrero", "quantity": "400 g", "category": "Pantry",
           "image": "https://images.openfoodfacts.org/x.jpg"}


@pytest.mark.parametrize("code", ["abc", "12345", "123456789012345", "12 34 56"])
def test_bad_barcodes_are_rejected(client, off, code):
    assert client.get(f"/api/food/barcode/{code}").status_code == 400
    assert off.calls == 0


def test_known_product_is_found_and_cached(client, off):
    off.products["3017624010701"] = NUTELLA
    r = client.get("/api/food/barcode/3017624010701").json()
    assert r["found"] and r["source"] == "off"
    assert (r["name"], r["brand"], r["category"]) == ("Nutella", "Ferrero", "Pantry")
    assert r["suggest"]["basis"] == "guess" and r["suggest"]["place"] == "Pantry"
    client.get("/api/food/barcode/3017624010701")
    assert off.calls == 1  # second scan answered from our own table


def test_unknown_product(client, off):
    r = client.get("/api/food/barcode/00000000").json()
    assert not r["found"] and r["source"] == "none" and r["error"] is None
    client.get("/api/food/barcode/00000000")
    assert off.calls == 1  # not asked again the same day


def test_offline_lookup_says_so_and_is_not_cached(client, off):
    off.fail = True
    r = client.get("/api/food/barcode/12345678").json()
    assert not r["found"] and r["error"]
    off.fail = False
    off.products["12345678"] = NUTELLA
    assert client.get("/api/food/barcode/12345678").json()["found"]


def test_adding_food_remembers_your_name_and_durations(client, off):
    off.products["3017624010701"] = NUTELLA
    client.get("/api/food/barcode/3017624010701")  # the scan, before you add it
    body = {"name": "Choc spread", "category": "Pantry", "place": "Pantry", "shelf_days": 60, "open_days": 30,
            "barcode": "3017624010701"}
    assert client.post("/api/food", json=body).status_code == 200
    r = client.get("/api/food/barcode/3017624010701").json()
    assert r["source"] == "user" and r["name"] == "Choc spread" and r["brand"] == "Ferrero"
    assert r["suggest"] == {"category": "Pantry", "place": "Pantry", "shelf_days": 60, "open_days": 30, "basis": "name"}
    assert r["in_stock"] == 1
    off.products["3017624010701"] = {**NUTELLA, "name": "Something else"}
    assert client.get("/api/food/barcode/3017624010701?refresh=true").json()["name"] == "Choc spread"  # yours wins


def test_unknown_barcode_named_by_you(client, off):
    client.post("/api/food", json={"name": "Local bread", "category": "Bakery", "shelf_days": 4, "barcode": "2000000000001"})
    r = client.get("/api/food/barcode/2000000000001").json()
    assert r["found"] and r["name"] == "Local bread" and r["category"] == "Bakery"


def test_bad_barcode_on_food_is_rejected(client):
    assert client.post("/api/food", json={"name": "x", "shelf_days": 3, "barcode": "nope"}).status_code == 400


def test_stale_entries_are_refreshed(client, off):
    off.products["12345670"] = NUTELLA
    client.get("/api/food/barcode/12345670")
    old = (datetime.now(timezone.utc) - timedelta(days=scanning.OFF_REFRESH_DAYS + 1)).isoformat()
    with closing(store.db()) as c:
        c.execute("UPDATE barcodes SET fetched_at=?", (old,))
        c.commit()
    client.get("/api/food/barcode/12345670")
    assert off.calls == 2


@pytest.mark.parametrize(
    "tags, expected",
    [
        (["en:dairies", "en:cheeses"], "Dairy"),
        (["en:frozen-foods", "en:meats"], "Frozen"),
        (["en:plant-based-foods-and-beverages", "en:snacks"], "Pantry"),  # "beverages" inside a tag isn't Drinks
        (["en:beverages"], "Drinks"),
        ([], ""),
    ],
)
def test_category_mapping(tags, expected):
    assert scanning._off_type(tags) == expected


def test_scan_page_is_served(client):
    r = client.get("/scan")
    assert r.status_code == 200 and "Scan food" in r.text
