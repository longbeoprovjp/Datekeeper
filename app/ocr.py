"""Read the text on a photo, on this machine (RapidOCR, no internet). Optional: if it isn't installed,
available() is False and the app simply doesn't offer date reading."""
import base64
import threading
from io import BytesIO

MAX_SIDE = 1600  # bigger photos are scaled down first: faster, and plenty for printed dates

_engine = None
_lock = threading.Lock()


def available():
    try:
        import cv2  # noqa: F401
        import rapidocr  # noqa: F401
    except ImportError:
        return False
    return True


def _get_engine():
    global _engine
    if _engine is None:
        from rapidocr import RapidOCR

        _engine = RapidOCR(params={"Global.log_level": "warning"})
    return _engine


def _lines(result):
    """Group the words OCR found into printed lines (top to bottom, left to right)."""
    if result is None or result.txts is None:
        return []
    words = []
    for box, text in zip(result.boxes, result.txts):
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        words.append({"x": min(xs), "top": min(ys), "bottom": max(ys), "text": text})
    words.sort(key=lambda w: (w["top"] + w["bottom"]) / 2)
    lines = []
    for w in words:
        mid = (w["top"] + w["bottom"]) / 2
        last = lines[-1] if lines else None
        if last and last["top"] <= mid <= last["bottom"]:
            last["words"].append(w)
            last["top"], last["bottom"] = min(last["top"], w["top"]), max(last["bottom"], w["bottom"])
        else:
            lines.append({"top": w["top"], "bottom": w["bottom"], "words": [w]})
    return [" ".join(w["text"] for w in sorted(ln["words"], key=lambda w: w["x"])) for ln in lines]


def open_image(data):
    """Bytes -> an upright RGB picture no bigger than MAX_SIDE. Raises ValueError if it isn't a picture."""
    from PIL import Image, ImageOps

    try:
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img)  # phone photos are often stored sideways with a "rotate me" note
        img = img.convert("RGB")
    except Exception as e:  # Pillow raises many kinds of errors for bad files
        raise ValueError("That isn't a picture this app can read") from e
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return img


def cleaned(img):
    """Faded or uneven print made darker and clearer: remove the background (packaging colour, shadows), then
    stretch what's left to full black. Tested on faded labels it took readable dates from 2 in 27 to 17 in 27."""
    import cv2
    import numpy as np
    from PIL import Image

    g = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY).astype(np.float32)
    background = cv2.GaussianBlur(g, (0, 0), 25)
    ink = np.clip(background - g, 0, None)            # how much darker than its surroundings each spot is
    ink /= np.percentile(ink, 99.5) + 1e-6
    out = (255 - np.clip(ink * 255, 0, 255)).astype(np.uint8)
    return Image.fromarray(cv2.cvtColor(out, cv2.COLOR_GRAY2RGB))


def contrast(img):
    """Local contrast boost (CLAHE): helps print that is faint but even."""
    import cv2
    import numpy as np
    from PIL import Image

    g = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
    g = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(g)
    return Image.fromarray(cv2.cvtColor(g, cv2.COLOR_GRAY2RGB))


def data_url(img, max_side=1200):
    """A small JPEG of the picture, ready to show in the page."""
    img = img.copy()
    img.thumbnail((max_side, max_side))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def read_text(img, angles=(0,)):
    """OCR the picture, once per angle (degrees counter-clockwise). Returns a list of text lines per angle."""
    with _lock:  # one at a time: it already uses every core
        engine = _get_engine()
        return [_lines(engine(img.rotate(a, expand=True) if a else img)) for a in angles]
