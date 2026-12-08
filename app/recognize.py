"""Recognise food in a photo, on this machine, with CLIP (an image/text model, ONNX; on a laptop CPU ~0.8 s per photo).

CLIP scores how well a photo matches a description, so it picks from a list instead of needing training: the
list in food_words.py plus every food name you've added before. Optional: needs onnxruntime + tokenizers and the
model files (scripts/get_models.py). If anything is missing, available() is False and the app doesn't offer it.
"""
import os
import threading

from app.food_words import FOODS, TEMPLATES

MODEL_DIR = os.environ.get(
    "CLIP_DIR", os.path.join(os.path.dirname(os.path.dirname(__file__)), "models", "clip-vit-large-patch14")
)
FILES = ("vision_model.onnx", "text_model.onnx", "tokenizer.json")
MEAN = (0.48145466, 0.4578275, 0.40821073)
STD = (0.26862954, 0.26130258, 0.27577711)
SIZE = 224
EOT = 49407  # end-of-text token; also used as padding (the text model only looks backwards, so it's harmless)

_lock = threading.Lock()
_vision = _text = _tok = None
_text_cache = {}  # description -> unit vector


def available():
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        import PIL  # noqa: F401
        import tokenizers  # noqa: F401
    except ImportError:
        return False
    return all(os.path.isfile(os.path.join(MODEL_DIR, f)) for f in FILES)


def _load():
    global _vision, _text, _tok
    if _vision is None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        cpu = ["CPUExecutionProvider"]
        _tok = Tokenizer.from_file(os.path.join(MODEL_DIR, "tokenizer.json"))
        _text = ort.InferenceSession(os.path.join(MODEL_DIR, "text_model.onnx"), opts, providers=cpu)
        _vision = ort.InferenceSession(os.path.join(MODEL_DIR, "vision_model.onnx"), opts, providers=cpu)


def _unit(v):
    import numpy as np

    return v / np.linalg.norm(v, axis=-1, keepdims=True)


def _embed_texts(texts):
    import numpy as np

    todo = [t for t in dict.fromkeys(texts) if t not in _text_cache]
    for i in range(0, len(todo), 64):
        batch = todo[i: i + 64]
        ids = [_tok.encode(t).ids[:77] for t in batch]
        width = max(map(len, ids))
        arr = np.full((len(ids), width), EOT, dtype=np.int64)
        for row, seq in enumerate(ids):
            arr[row, : len(seq)] = seq
        for t, v in zip(batch, _unit(_text.run(None, {"input_ids": arr})[0])):
            _text_cache[t] = v
    return np.stack([_text_cache[t] for t in texts])


def _label_vectors(labels):
    """One vector per food: the average over a few phrasings ("a photo of ...", "a close-up photo of ...")."""
    texts = [tmpl.format(desc) for _, desc in labels for tmpl in TEMPLATES]
    v = _embed_texts(texts).reshape(len(labels), len(TEMPLATES), -1).mean(axis=1)
    return _unit(v)


def _pixels(img):
    """CLIP's own preparation: shortest side to 224, centre square, normalise. Plus a mirrored copy."""
    import numpy as np
    from PIL import Image

    w, h = img.size
    k = SIZE / min(w, h)
    img = img.convert("RGB").resize((max(SIZE, round(w * k)), max(SIZE, round(h * k))), Image.BICUBIC)
    w, h = img.size
    left, top = (w - SIZE) // 2, (h - SIZE) // 2
    a = np.asarray(img.crop((left, top, left + SIZE, top + SIZE)), dtype=np.float32) / 255.0
    a = ((a - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)).transpose(2, 0, 1)
    return np.stack([a, a[:, :, ::-1]])


def recognise(img, extra_names=(), top=5):
    """img: a PIL picture. extra_names: {name: type} of foods you've added before (also candidates).
    Returns [{"name", "category", "score"}], best first; score is a 0..1 share among the candidates."""
    import numpy as np

    known = {n.casefold() for n, _, _ in FOODS}
    labels = [(n, f"{n} ({more})" if more else n) for n, _, more in FOODS]
    types = {n: c for n, c, _ in FOODS}
    for name, cat in dict(extra_names).items():
        if name.casefold() not in known:
            known.add(name.casefold())
            labels.append((name, name))
            types[name] = cat or "Other"
    with _lock:
        _load()
        lv = _label_vectors(labels)
        iv = _unit(_unit(_vision.run(None, {"pixel_values": _pixels(img)})[0]).mean(axis=0))
    logits = 100.0 * lv @ iv
    p = np.exp(logits - logits.max())
    p /= p.sum()
    order = np.argsort(-p)[:top]
    return [{"name": labels[i][0], "category": types[labels[i][0]], "score": round(float(p[i]), 3)} for i in order]
