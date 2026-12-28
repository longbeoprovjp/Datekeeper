"""Reading expiry dates: the text parser (always), and the photo endpoint (real OCR only if it's installed)."""
import glob
from datetime import date
from io import BytesIO

import pytest

from app import scanning, ocr
from app.dates import find_dates

TODAY = date(2026, 11, 20)


def top(lines, order="MDY"):
    r = find_dates(lines, TODAY, order=order)
    return (r[0]["date"], r[0]["label"]) if r else None


@pytest.mark.parametrize(
    "lines, expected",
    [
        (["BEST BEFORE", "12/31/2027  L4421"], ("2027-12-31", "expiry")),     # label on the line above
        (["EXP 2O27-O3-15"], ("2027-03-15", "expiry")),                       # O read instead of 0
        (["BB12/31/27"], ("2027-12-31", "expiry")),                           # "BB" stuck to the date
        (["BEST BY MAR 15 2027"], ("2027-03-15", "expiry")),
        (["USE BY 15 MAR 2027"], ("2027-03-15", "expiry")),
        (["USE BY 15MAR27"], ("2027-03-15", "expiry")),
        (["BB 12/2027"], ("2027-12-31", "expiry")),                           # month only = end of the month
        (["BEST BEFORE END FEB 2028"], ("2028-02-29", "expiry")),
        (["BEST IF USED BY", "JAN 05 27"], ("2027-01-05", "expiry")),
        (["EXP: 20270115"], ("2027-01-15", "expiry")),
        (["NSX 20/10/2026", "HSD 20/10/2027"], ("2027-10-20", "expiry")),     # Vietnamese labels
        (["MFG 01/10/2026 EXP 01/10/2027"], ("2027-01-10", "expiry")),
        (["EXP 01/10/2027 MFG 01/10/2026"], ("2027-01-10", "expiry")),
        (["PRICE $4.25", "28/02/2027"], ("2027-02-28", "")),                  # a price isn't a date
        (["PACKED 03/11/2026", "05/12/2026"], ("2026-12-05", "")),            # unlabelled beats made-on
        (["EXP 2027 MAR 15"], ("2027-03-15", "expiry")),                      # year first, month by name
        (["EXP 2027MAR15"], ("2027-03-15", "expiry")),
        (["BB 2027 SEPT. 5"], ("2027-09-05", "expiry")),
        (["USE BY 1ST MAR 2027"], ("2027-03-01", "expiry")),                  # ordinal day, not month only
        (["BEST BY MAR 2ND, 2027"], ("2027-03-02", "expiry")),
        (["DLUO 15 MARS 2027"], ("2027-03-15", "expiry")),                    # French, Spanish, German
        (["A CONSOMMER AVANT 5 FEVR 2028"], ("2028-02-05", "expiry")),
        (["CAD 03 ENE 2028"], ("2028-01-03", "expiry")),
        (["CONSUMIR PREFERENTEMENTE ANTES DE", "FIN DIC 2027"], ("2027-12-31", "expiry")),
        (["MHD 20 MÄRZ 2027"], ("2027-03-20", "expiry")),
        (["ZU VERBRAUCHEN BIS 3 DEZ 2027"], ("2027-12-03", "expiry")),
        (["HERGESTELLT 20.02.2027 MHD 20.08.2027"], ("2027-08-20", "expiry")),
    ],
)
def test_finds_the_expiry_date(lines, expected):
    assert top(lines) == expected


@pytest.mark.parametrize("lines", [["500 G  1.5 L"], ["L4421 08:15"], ["31/31/2027"], ["EXP 12/03/1999"], []])
def test_no_date(lines):
    assert find_dates(lines, TODAY) == []


def test_ambiguous_dates_offer_both_readings_in_the_preferred_order():
    mdy = find_dates(["EXP 03/04/2027"], TODAY, order="MDY")
    assert [(c["date"], c["order"]) for c in mdy] == [("2027-03-04", "MDY"), ("2027-04-03", "DMY")]
    dmy = find_dates(["EXP 03/04/2027"], TODAY, order="DMY")
    assert dmy[0]["date"] == "2027-04-03"


def test_only_one_valid_reading_is_not_ambiguous():
    (c,) = find_dates(["EXP 25/03/2027"], TODAY, order="MDY")
    assert c["date"] == "2027-03-25" and c["order"] is None


def test_made_on_date_is_labelled():
    r = find_dates(["MFG 2026-11-01"], TODAY)
    assert r[0]["label"] == "made"


# ---------- the photo endpoint ----------

def _png(lines, angle=0):
    from PIL import Image, ImageDraw, ImageFont

    fonts = sorted(glob.glob("/usr/share/fonts/**/*Mono*Bold.ttf", recursive=True))
    if not fonts:
        pytest.skip("no font to draw a test label with")
    font = ImageFont.truetype(fonts[0], 44)
    img = Image.new("RGB", (760, 90 + 70 * len(lines)), (236, 226, 204))
    d = ImageDraw.Draw(img)
    for i, t in enumerate(lines):
        d.text((40, 40 + 70 * i), t, font=font, fill=(25, 25, 25))
    if angle:
        img = img.rotate(angle, expand=True, fillcolor=(236, 226, 204))
    buf = BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


needs_ocr = pytest.mark.skipif(not ocr.available(), reason="OCR not installed (requirements-ocr.txt)")


@needs_ocr
def test_reads_the_date_off_a_photo(client):
    r = client.post("/api/food/read-date", files={"file": ("p.png", _png(["BEST BEFORE", "15 MAR 2027  L4421"]), "image/png")})
    assert r.status_code == 200, r.text
    assert r.json()["dates"][0]["date"] == "2027-03-15"


@needs_ocr
def test_reads_a_sideways_date(client):
    r = client.post("/api/food/read-date", files={"file": ("p.png", _png(["EXP 2027-06-30"], angle=90), "image/png")})
    assert r.json()["dates"][0]["date"] == "2027-06-30"


def test_rejects_things_that_are_not_pictures(client, monkeypatch):
    pytest.importorskip("PIL")
    monkeypatch.setattr(ocr, "available", lambda: True)
    r = client.post("/api/food/read-date", files={"file": ("x.png", b"not a picture", "image/png")})
    assert r.status_code == 400
    r = client.post("/api/food/read-date", files={"file": ("x.png", b"\x89PNG\r\n\x1a\nbroken", "image/png")})
    assert r.status_code == 400


WEBP = b"RIFF\x24\0\0\0WEBPVP8 " + b"\0" * 32
WAV = b"RIFF\x24\0\0\0WAVEfmt " + b"\0" * 32


def test_photo_check_refuses_wav_but_takes_webp(monkeypatch):
    from types import SimpleNamespace
    from fastapi import HTTPException
    monkeypatch.setattr(ocr, "open_image", lambda data: "opened")
    photo = lambda data: scanning._photo(SimpleNamespace(file=BytesIO(data)))  # noqa: E731
    assert photo(WEBP) == "opened"
    with pytest.raises(HTTPException) as e:
        photo(WAV)
    assert e.value.status_code == 400


def test_too_big(client, monkeypatch):
    pytest.importorskip("PIL")
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(scanning, "MAX_PHOTO_BYTES", 100)
    r = client.post("/api/food/read-date", files={"file": ("x.jpg", b"\xff\xd8\xff" + b"0" * 200, "image/jpeg")})
    assert r.status_code == 413


def test_says_when_ocr_is_not_installed(client, monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)
    assert client.get("/api/food/read-date").json() == {"available": False}
    r = client.post("/api/food/read-date", files={"file": ("x.png", b"\x89PNG\r\n\x1a\n", "image/png")})
    assert r.status_code == 503
