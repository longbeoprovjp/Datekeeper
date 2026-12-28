"""The Customize screen's setups, the app's name and icon, and the phone background."""

import pytest

from app import themes

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
JPEG = b"\xff\xd8\xff" + b"\0" * 64


@pytest.mark.parametrize("name,desc,scheme,colors", themes.SETUPS, ids=[s[0] for s in themes.SETUPS])
def test_every_setup_is_complete_and_readable(name, desc, scheme, colors):
    assert set(colors) == set(themes.ROLES)
    assert themes.problems(colors) == []
    assert scheme in ("light", "dark") and name in themes.FADE


def test_theme_config_is_served(client):
    got = client.get("/api/themes").json()
    assert len(got["setups"]) == len(themes.SETUPS) and got["roles"] == themes.ROLES


def test_the_name_can_be_changed_but_not_emptied(client):
    assert client.put("/api/settings", json={"app_name": "  Our   house "}).json()["app_name"] == "Our house"
    assert client.get("/api/brand").json()["name"] == "Our house"
    assert client.get("/manifest.webmanifest").json()["name"] == "Our house"
    assert client.put("/api/settings", json={"app_name": "   "}).status_code == 400
    assert client.put("/api/settings", json={"app_name": "x" * 41}).status_code == 400


def test_icon_upload_replaces_the_built_in_one_until_removed(client):
    builtin = client.get("/brand/icon-192.png").content
    files = {f"i{n}": (f"icon-{n}.png", PNG, "image/png") for n in (512, 192, 180, 64)}
    assert client.post("/api/icon", files=files).json()["icon"]
    assert client.get("/brand/icon-192.png").content == PNG
    assert client.delete("/api/icon").json()["icon"] == ""
    assert client.get("/brand/icon-192.png").content == builtin
    assert client.get("/brand/icon-77.png").status_code == 404


def test_icons_must_be_png(client):
    files = {f"i{n}": (f"icon-{n}.jpg", JPEG, "image/jpeg") for n in (512, 192, 180, 64)}
    assert client.post("/api/icon", files=files).status_code == 400


def test_phone_background_is_separate_from_the_computer_one(client):
    up = client.post("/api/background?slot=mobile", files={"file": ("bg", JPEG, "image/jpeg")}).json()
    assert up["bg_mobile"] and not up["bg"]
    assert client.get("/api/background?slot=mobile").content == JPEG
    assert client.get("/api/background").status_code == 404
    assert client.delete("/api/background?slot=mobile").json()["bg_mobile"] == ""
    assert client.get("/api/background?slot=nope").status_code == 400


def test_background_webp_must_really_be_webp(client):
    webp = b"RIFF\x24\0\0\0WEBPVP8 " + b"\0" * 32
    wav = b"RIFF\x24\0\0\0WAVEfmt " + b"\0" * 32
    assert client.post("/api/background", files={"file": ("bg", wav, "image/webp")}).status_code == 400
    assert client.post("/api/background", files={"file": ("bg", webp, "image/webp")}).json()["bg"]
    assert client.get("/api/background").content == webp
