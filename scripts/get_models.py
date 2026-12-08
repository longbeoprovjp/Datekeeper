"""Download the food-photo recognition model (CLIP, ONNX) into models/. Run once:

    .venv/bin/python scripts/get_models.py          # large: best, ~1.7 GB, ~0.8 s per photo on a laptop CPU
    .venv/bin/python scripts/get_models.py base     # base: ~0.6 GB, ~0.15 s, a bit less accurate

Files come from a fixed version on Hugging Face and are checked against their known SHA-256, so what you run is
exactly what was tested. If you use "base", start the app with CLIP_DIR=models/clip-vit-base-patch16.
"""
import hashlib
import os
import sys
import urllib.request

MODELS = {
    "large": ("Xenova/clip-vit-large-patch14", "c307790166907339eed5a9a53a249af534102536", "clip-vit-large-patch14", {
        "onnx/vision_model.onnx": "ff49f8aa57c7abfd26e382eb083e4dbf988505223a9bd3767dbfd4e729206709",
        "onnx/text_model.onnx": "a86051a90491b97e2ea1d0351ef664926735bca7536034384f901915ee91fd69",
        "tokenizer.json": "72ed5c96db5729294468543e4bc75fce14ca63f58e37300290189ba1c1e52b85",
    }),
    "base": ("Xenova/clip-vit-base-patch16", "342fdf2f67aded64d138ff074745fb4a5d2bba5f", "clip-vit-base-patch16", {
        "onnx/vision_model.onnx": "b5170b47c0ecc667c9af5b42ed460c341377706d1466d177798c65fe49ea1e6b",
        "onnx/text_model.onnx": "19f40c7988af119fc50dabfe8015da8595c0372000e2c1f1a6289e35930577aa",
        "tokenizer.json": "72ed5c96db5729294468543e4bc75fce14ca63f58e37300290189ba1c1e52b85",
    }),
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "large"
    if which not in MODELS:
        sys.exit(f"Pick one of: {', '.join(MODELS)}")
    repo, rev, folder, files = MODELS[which]
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "models", folder)
    os.makedirs(out, exist_ok=True)
    for src, want in files.items():
        dest = os.path.join(out, os.path.basename(src))
        if os.path.exists(dest) and sha256(dest) == want:
            print(f"have {dest}")
            continue
        url = f"https://huggingface.co/{repo}/resolve/{rev}/{src}"
        print(f"downloading {url}")
        tmp = dest + ".part"
        urllib.request.urlretrieve(url, tmp)
        if sha256(tmp) != want:
            os.remove(tmp)
            sys.exit(f"{src}: checksum doesn't match - not using it")
        os.replace(tmp, dest)
    print(f"ready: {out}")


if __name__ == "__main__":
    main()
