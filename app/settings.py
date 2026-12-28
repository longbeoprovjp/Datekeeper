"""App settings, the name and icon, and the background pictures (one for computers, one for phones)."""

import glob
import os
import re
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from app import store, themes
from app.store import public_settings, set_setting, set_settings
from app.util import HEX_RE, IMAGE_TYPES, STATIC, image_matches


router = APIRouter()

# ---------- settings & background image ----------

MAX_BG_BYTES = 10 * 1024 * 1024

class SettingsIn(BaseModel):
    accent: Optional[str] = None
    theme: Optional[str] = None
    panel_opacity: Optional[float] = None
    food_alarm_on: Optional[bool] = None
    food_alarm_time: Optional[str] = None
    food_alarm_pct: Optional[int] = None
    food_overlay: Optional[bool] = None
    app_name: Optional[str] = None


@router.get("/api/settings")
def read_settings():
    return public_settings()


@router.put("/api/settings")
def update_settings(body: SettingsIn):
    values = {}
    if body.accent is not None:
        if not HEX_RE.fullmatch(body.accent):
            raise HTTPException(400, "accent must be #rrggbb")
        values["accent"] = body.accent.lower()
    if body.theme is not None:
        if body.theme not in ("auto", "light", "dark"):
            raise HTTPException(400, "theme must be auto, light or dark")
        values["theme"] = body.theme
    if body.panel_opacity is not None:
        values["panel_opacity"] = str(min(1.0, max(0.3, body.panel_opacity)))
    if body.food_alarm_on is not None:
        values["food_alarm_on"] = "1" if body.food_alarm_on else "0"
    if body.food_alarm_time is not None:
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", body.food_alarm_time):
            raise HTTPException(400, "alarm time must look like 06:00")
        values["food_alarm_time"] = body.food_alarm_time
    if body.food_alarm_pct is not None:
        values["food_alarm_pct"] = str(min(50, max(5, body.food_alarm_pct)))
    if body.food_overlay is not None:
        values["food_overlay"] = "1" if body.food_overlay else "0"
    if body.app_name is not None:
        name = " ".join(body.app_name.split())
        if not 1 <= len(name) <= 40:
            raise HTTPException(400, "The name must be 1 to 40 characters")
        values["app_name"] = name
    set_settings(values)
    return public_settings()


@router.get("/api/themes")
def theme_config():
    """Colour roles, readability pairs and ready-made setups for the Customize screen."""
    return themes.config()


BG_SLOTS = {"desktop": ("background", "bg"), "mobile": ("background-mobile", "bg_mobile")}   # file name, setting


def _slot(slot):
    if slot not in BG_SLOTS:
        raise HTTPException(400, "slot must be desktop or mobile")
    return BG_SLOTS[slot]


def _bg_files(slot="desktop"):
    return glob.glob(os.path.join(store.DATA_DIR, BG_SLOTS[slot][0] + ".*"))


async def _read_image(file, limit):
    kind = IMAGE_TYPES.get(file.content_type or "")
    if not kind:
        raise HTTPException(400, "Use a PNG, JPEG, WebP or GIF image")
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Image too large (max {limit // (1024 * 1024)} MB)")
    if not image_matches(data, file.content_type):
        raise HTTPException(400, "File contents don't look like that image type")
    return kind[0], data


@router.post("/api/background")
async def upload_background(file: UploadFile = File(...), slot: str = "desktop"):
    name, key = _slot(slot)
    ext, data = await _read_image(file, MAX_BG_BYTES)
    for f in _bg_files(slot):
        os.remove(f)
    with open(os.path.join(store.DATA_DIR, f"{name}.{ext}"), "wb") as fh:
        fh.write(data)
    set_setting(key, f"{ext}-{int(datetime.now().timestamp())}")
    return public_settings()


@router.delete("/api/background")
def delete_background(slot: str = "desktop"):
    _, key = _slot(slot)
    for f in _bg_files(slot):
        os.remove(f)
    set_setting(key, "")
    return public_settings()


@router.get("/api/background")
def get_background(slot: str = "desktop"):
    _slot(slot)
    files = _bg_files(slot)
    if not files:
        raise HTTPException(404, "no background set")
    return FileResponse(files[0], headers={"X-Content-Type-Options": "nosniff"})


# ---------- the app's name and icon ----------

ICON_SIZES = (512, 192, 180, 64)   # home screen (Android), manifest, iPhone home screen, browser tab
MAX_ICON_BYTES = 2 * 1024 * 1024


def _icon_path(size):
    return os.path.join(store.DATA_DIR, f"icon-{size}.png")


@router.post("/api/icon")
async def upload_icon(i512: UploadFile = File(...), i192: UploadFile = File(...), i180: UploadFile = File(...),
                      i64: UploadFile = File(...)):
    """The page cuts the picture into the four square PNG sizes (no image library needed here)."""
    got = {}
    for size, f in zip(ICON_SIZES, (i512, i192, i180, i64)):
        ext, data = await _read_image(f, MAX_ICON_BYTES)
        if ext != "png":
            raise HTTPException(400, "Icons are sent as PNG")
        got[size] = data
    for size, data in got.items():
        with open(_icon_path(size), "wb") as fh:
            fh.write(data)
    set_setting("icon", str(int(datetime.now().timestamp())))
    return public_settings()


@router.delete("/api/icon")
def delete_icon():
    for size in ICON_SIZES:
        if os.path.exists(_icon_path(size)):
            os.remove(_icon_path(size))
    set_setting("icon", "")
    return public_settings()


@router.get("/brand/icon-{size}.png")
def brand_icon(size: int):
    if size not in ICON_SIZES:
        raise HTTPException(404)
    custom = _icon_path(size)
    if os.path.exists(custom):
        return FileResponse(custom, media_type="image/png")
    return FileResponse(os.path.join(STATIC, f"logo-{size}.png"), media_type="image/png")   # the built-in logo


@router.get("/api/brand")
def brand():
    """The name and icon version: open, so the sign-in page can show them."""
    s = public_settings()
    return {"name": s["app_name"], "icon": s["icon"]}


@router.get("/manifest.webmanifest")
def manifest():
    """Lets phones add the app to the home screen with this home's name and icon."""
    s = public_settings()
    v = s["icon"] or "0"
    return JSONResponse({
        "name": s["app_name"], "short_name": s["app_name"][:12], "start_url": "/", "scope": "/", "id": "/",
        "display": "standalone", "background_color": "#f4f2ee", "theme_color": "#e88426",
        "icons": [{"src": f"/brand/icon-{n}.png?v={v}", "sizes": f"{n}x{n}", "type": "image/png", "purpose": "any"}
                  for n in (192, 512)]}, media_type="application/manifest+json")
