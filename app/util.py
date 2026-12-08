"""Small helpers shared by the other modules: text and date formats, the static folder, accepted image types."""

import os
import re
import unicodedata
from datetime import date, datetime

from fastapi import HTTPException


STATIC = os.path.join(os.path.dirname(__file__), "static")
HEX_RE = re.compile(r"#[0-9a-fA-F]{6}")
IMAGE_TYPES = {
    "image/png": ("png", b"\x89PNG\r\n\x1a\n"),
    "image/jpeg": ("jpg", b"\xff\xd8\xff"),
    "image/webp": ("webp", b"RIFF"),
    "image/gif": ("gif", b"GIF8"),
}
def _norm(s):
    """Lowercase and strip accents so 'me' finds 'Mẹ' and 'dau' finds 'Đậu'."""
    s = unicodedata.normalize("NFKD", (s or "").replace("đ", "d").replace("Đ", "D"))
    return "".join(ch for ch in s if not unicodedata.combining(ch)).casefold()


def _iso(v):
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    return None


def _day(s):
    try:
        return date.fromisoformat(s[:10])
    except (TypeError, ValueError):
        raise HTTPException(400, "Bad date")
