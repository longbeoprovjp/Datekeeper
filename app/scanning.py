"""Adding food by phone: barcodes (Open Food Facts), expiry dates read from photos, food recognised in photos."""

import os
import re
from contextlib import closing
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, File, HTTPException, UploadFile

from app import dates, ocr, recognize
from app.store import db
from app.util import _norm, looks_like_image


router = APIRouter()

# ---------- barcodes ----------
#
# A scanned barcode is looked up in our own table first (so a repeat scan works offline and keeps the name you
# gave it), then in Open Food Facts (free, no account). Only the barcode number is sent to Open Food Facts.

OFF_URL = os.environ.get("OFF_URL", "https://world.openfoodfacts.org/api/v2/product/{code}.json")
OFF_FIELDS = "product_name,product_name_en,generic_name,brands,quantity,categories_tags,image_front_small_url"
OFF_REFRESH_DAYS = 30   # re-ask Open Food Facts about a product it knew after this long
OFF_RETRY_DAYS = 1      # ... and about one it didn't know (it may have been added since)

# Open Food Facts category tags -> our types. Checked in this order; the first type with a matching tag wins.
OFF_TYPE_TAGS = [
    ("Frozen", {"en:frozen-foods", "en:frozen-desserts", "en:ice-creams", "en:frozen-vegetables", "en:frozen-meals"}),
    ("Drinks", {"en:beverages", "en:waters", "en:juices", "en:sodas", "en:coffees", "en:teas", "en:alcoholic-beverages",
                "en:plant-based-milks", "en:fruit-juices", "en:carbonated-drinks"}),
    ("Dairy", {"en:dairies", "en:milks", "en:cheeses", "en:yogurts", "en:butters", "en:creams", "en:eggs"}),
    ("Meat & fish", {"en:meats", "en:fishes", "en:seafood", "en:poultries", "en:hams", "en:sausages", "en:prepared-meats"}),
    ("Bakery", {"en:breads", "en:pastries", "en:cakes", "en:viennoiseries", "en:biscuits-and-cakes"}),
    ("Produce", {"en:fresh-fruits", "en:fresh-vegetables", "en:fruits", "en:vegetables", "en:salads"}),
]
TYPE_PLACE = {"Frozen": "Freezer", "Dairy": "Fridge", "Meat & fish": "Fridge", "Produce": "Fridge", "Leftovers": "Fridge"}
# A first guess at how long things last, used only when you've never added this food or type before
TYPE_DAYS = {"Produce": 7, "Dairy": 10, "Meat & fish": 3, "Bakery": 5, "Frozen": 90, "Pantry": 180,
             "Drinks": 30, "Leftovers": 4, "Other": 7}


def _check_barcode(code):
    code = (code or "").strip()
    if not re.fullmatch(r"\d{6,14}", code):
        raise HTTPException(400, "A barcode is 6 to 14 digits")
    return code


def _off_type(tags):
    tags = set(tags or [])
    for name, wanted in OFF_TYPE_TAGS:
        if tags & wanted:
            return name
    return "Pantry" if tags else ""


async def _off_lookup(code):
    """Ask Open Food Facts about a barcode. Returns a dict, None if it doesn't know it, or raises on network trouble."""
    async with httpx.AsyncClient(timeout=8, follow_redirects=False,
                                 headers={"User-Agent": "HomeCalendar/1.0 (self-hosted food tracker)"}) as client:
        r = await client.get(OFF_URL.format(code=code), params={"fields": OFF_FIELDS})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    data = r.json()
    p = data.get("product") or {}
    if data.get("status") != 1 or not p:
        return None
    name = (p.get("product_name") or p.get("product_name_en") or p.get("generic_name") or "").strip()
    image = p.get("image_front_small_url") or ""
    return {
        "name": name[:120],
        "brand": (p.get("brands") or "").split(",")[0].strip()[:80],
        "quantity": (p.get("quantity") or "").strip()[:40],
        "category": _off_type(p.get("categories_tags")),
        "image": image if image.startswith("https://") else "",
    }


def _remember_barcode(c, d):
    """You added food with this barcode: from now on the barcode means that name and type."""
    row = c.execute("SELECT brand, quantity, image FROM barcodes WHERE code=?", (d["barcode"],)).fetchone()
    c.execute(
        "INSERT INTO barcodes (code,name,brand,quantity,category,image,source,fetched_at) VALUES (?,?,?,?,?,?,'user',?) "
        "ON CONFLICT(code) DO UPDATE SET name=excluded.name, category=excluded.category, source='user', "
        "fetched_at=excluded.fetched_at",
        (d["barcode"], d["name"], row["brand"] if row else "", row["quantity"] if row else "", d["category"],
         row["image"] if row else "", datetime.now(timezone.utc).isoformat()),
    )


def _food_suggestion(c, name, category):
    """Durations and place to pre-fill: what you used last time for this food, else this type, else a rough guess."""
    for key in (f"name:{_norm(name)}" if name else None, f"type:{_norm(category)}" if category else None):
        if key:
            row = c.execute("SELECT * FROM food_memory WHERE key=?", (key,)).fetchone()
            if row:
                return {"category": row["category"], "place": row["place"], "shelf_days": row["shelf_days"],
                        "open_days": row["open_days"], "basis": key.split(":")[0]}
    cat = category or "Other"
    return {"category": cat, "place": TYPE_PLACE.get(cat, "Pantry"), "shelf_days": TYPE_DAYS.get(cat, 7),
            "open_days": None, "basis": "guess"}


@router.get("/api/food/barcode/{code}")
async def barcode_lookup(code: str, refresh: bool = False):
    code = _check_barcode(code)
    now = datetime.now(timezone.utc)
    with closing(db()) as c:
        row = c.execute("SELECT * FROM barcodes WHERE code=?", (code,)).fetchone()
    info, error = (dict(row) if row else None), None
    stale = True
    if info:
        age = now - datetime.fromisoformat(info["fetched_at"])
        stale = (info["source"] == "off" and age > timedelta(days=OFF_REFRESH_DAYS)) or (
            info["source"] == "none" and age > timedelta(days=OFF_RETRY_DAYS))
    if info is None or (info["source"] != "user" and (stale or refresh)):
        try:
            found = await _off_lookup(code)
        except (httpx.HTTPError, ValueError) as e:
            found, error = None, f"Couldn't reach Open Food Facts ({type(e).__name__})"
        if not error:
            info = {"code": code, **(found or {"name": "", "brand": "", "quantity": "", "category": "", "image": ""}),
                    "source": "off" if found else "none", "fetched_at": now.isoformat()}
            with closing(db()) as c:
                c.execute(
                    "INSERT INTO barcodes (code,name,brand,quantity,category,image,source,fetched_at) "
                    "VALUES (:code,:name,:brand,:quantity,:category,:image,:source,:fetched_at) "
                    "ON CONFLICT(code) DO UPDATE SET name=excluded.name,brand=excluded.brand,"
                    "quantity=excluded.quantity,category=excluded.category,image=excluded.image,"
                    "source=excluded.source,fetched_at=excluded.fetched_at WHERE barcodes.source != 'user'", info)
                c.commit()
                info = dict(c.execute("SELECT * FROM barcodes WHERE code=?", (code,)).fetchone())
    info = info or {"code": code, "name": "", "brand": "", "quantity": "", "category": "", "image": "", "source": "none"}
    with closing(db()) as c:
        suggest = _food_suggestion(c, info["name"], info["category"])
        count = c.execute("SELECT COUNT(*) FROM foods WHERE barcode=? AND status='active'", (code,)).fetchone()[0]
    return {
        "code": code,
        "found": bool(info["name"]),
        "source": info["source"],       # user | off | none
        "name": info["name"],
        "brand": info["brand"],
        "quantity": info["quantity"],
        "category": info["category"] or suggest["category"],
        "image": info["image"],
        "suggest": suggest,
        "in_stock": count,               # how many of these you already have
        "error": error,
    }


MAX_PHOTO_BYTES = 15 * 1024 * 1024


@router.get("/api/food/read-date")
def read_date_available():
    """Whether this server can read dates off photos (the OCR part is an optional install)."""
    return {"available": ocr.available()}


def _photo(file):
    """An uploaded photo -> an upright picture, or a clear error. Photos are never saved."""
    data = file.file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "That photo is too big (15 MB at most)")
    if not looks_like_image(data):
        raise HTTPException(400, "Send a JPEG, PNG, WebP or GIF picture")
    try:
        return ocr.open_image(data)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/food/read-date")
def read_date(file: UploadFile = File(...), order: str = "MDY"):
    """A photo of the date printed on a package -> the dates found on it, most likely expiry date first.
    Runs on this machine; the photo isn't kept. order (MDY or DMY) decides how 03/04/27 is read first."""
    if not ocr.available():
        raise HTTPException(503, "Date reading isn't installed on the server (see README: requirements-ocr.txt)")
    img = _photo(file)
    clean = ocr.cleaned(img)
    # Try the photo as it is, then cleaned-up versions (faded print), then sideways (cans, bottles). Stop at the
    # first that finds a date marked as the expiry; otherwise keep the first that found any date at all.
    best_lines, best = None, []
    attempts = [(img, 0), (clean, 0), (ocr.contrast(img), 0), (img, 90), (img, 270), (clean, 90), (clean, 270)]
    for picture, angle in attempts:
        (lines,) = ocr.read_text(picture, angles=(angle,))
        found = dates.find_dates(lines, order=order)
        if best_lines is None or (found and not best):
            best_lines, best = lines, found
        if found and found[0]["label"] == "expiry":
            best_lines, best = lines, found
            break
    # the cleaned-up picture is easier for people to read too, when it has to be typed in by hand
    return {"dates": best, "lines": best_lines[:40], "cleaned": ocr.data_url(clean)}


def _your_food_names():
    """Foods you've added by hand before (with their type), so the recogniser can pick them too."""
    with closing(db()) as c:
        rows = c.execute(
            "SELECT name, category FROM foods WHERE barcode IS NULL GROUP BY name COLLATE NOCASE "
            "ORDER BY MAX(id) DESC LIMIT 300").fetchall()
    return {r["name"]: r["category"] for r in rows}


def _warm_recogniser():
    try:
        from PIL import Image

        recognize.recognise(Image.new("RGB", (224, 224)), _your_food_names())
    except Exception as e:  # never let a model problem stop the app from starting
        print(f"food recogniser didn't load: {e}")


@router.get("/api/food/recognize")
def recognize_available():
    return {"available": recognize.available()}


@router.post("/api/food/recognize")
def recognize_food(file: UploadFile = File(...)):
    """A photo of food without a barcode (fruit, veg, leftovers) -> the most likely foods, best first, each with
    the type, place and durations to pre-fill. Runs on this machine; the photo isn't kept."""
    if not recognize.available():
        raise HTTPException(503, "Food recognition isn't installed on the server (see README)")
    img = _photo(file)
    matches = recognize.recognise(img, _your_food_names())
    with closing(db()) as c:
        for m in matches:
            m["suggest"] = _food_suggestion(c, m["name"], m["category"])
    return {"matches": matches}
