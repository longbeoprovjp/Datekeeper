"""The optional household password: sign-in, sessions, and the keys for the .ics export and the home dashboard."""

import hashlib
import hmac
import os
import secrets
from contextlib import closing
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from app.store import db
from app.util import STATIC


router = APIRouter()

# ---------- optional household password ----------
#
# Off until someone sets a password in Settings. Then every page and API call needs a signed-in browser (a random
# session cookie, valid for SESSION_DAYS), except the sign-in page itself, static files (scripts, icons: no data) and
# the .ics export link, which carries its own key so calendar apps can subscribe. Forgot it? scripts/reset_password.py

SESSION_COOKIE = "hc_session"
SESSION_DAYS = 180
OPEN_PATHS = {"/login", "/api/auth", "/api/login", "/api/logout", "/api/brand", "/manifest.webmanifest"}
MIN_PASSWORD = 6
_failed = {}   # client -> (failures in a row, locked until)


def _hash_password(pw, salt=None):
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"scrypt$16384$8$1${salt.hex()}${key.hex()}"


def _password_ok(pw, stored):
    try:
        _, n, r, p, salt, key = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=len(key) // 2)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), key)


def _stored_password():
    with closing(db()) as c:
        r = c.execute("SELECT value FROM settings WHERE key='password_hash'").fetchone()
    return r[0] if r and r[0] else None


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def _session_ok(request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return False
    oldest = (datetime.now(timezone.utc) - timedelta(days=SESSION_DAYS)).isoformat()
    with closing(db()) as c:
        r = c.execute("SELECT last_seen FROM sessions WHERE token_hash=? AND created_at >= ?", (_token_hash(token), oldest)).fetchone()
        if r and r[0][:10] != date.today().isoformat():   # note when it was last used, at most once a day
            c.execute("UPDATE sessions SET last_seen=? WHERE token_hash=?", (datetime.now(timezone.utc).isoformat(), _token_hash(token)))
            c.commit()
    return r is not None


def _new_session(c, request, response):
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc).isoformat()
    c.execute("INSERT INTO sessions (token_hash, created_at, last_seen) VALUES (?,?,?)", (_token_hash(token), now, now))
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax", secure=secure, path="/")


def _feed_key_ok(request):
    given = request.query_params.get("key", "")
    with closing(db()) as c:
        r = c.execute("SELECT value FROM settings WHERE key='feed_key'").fetchone()
    return bool(given and r and r[0]) and hmac.compare_digest(given, r[0])


# The home dashboard reads one summary (/api/dashboard) with its own key instead of the household password.
# Set DASHBOARD_KEY in the environment (e.g. .env next to docker-compose.yml); the dashboard sends it in the
# X-Dashboard-Key header. It opens nothing else, and only reads.
DASHBOARD_KEY = os.environ.get("DASHBOARD_KEY", "")


def _dashboard_key_ok(request):
    given = request.headers.get("x-dashboard-key", "")
    return bool(DASHBOARD_KEY and given) and hmac.compare_digest(given, DASHBOARD_KEY)


def _tailscale_ok(request):
    """HOME_CALENDAR_TAILSCALE_USERS: Tailscale logins (comma-separated) that count as signed in when the page comes
    through `tailscale serve`, which adds a Tailscale-User-Login header. Only set it when the app's port can be reached
    by nothing but tailscale serve (e.g. "127.0.0.1:8000:8000"): anything that reaches the port directly could write
    that header itself."""
    users = {u.strip().lower() for u in os.environ.get("HOME_CALENDAR_TAILSCALE_USERS", "").split(",") if u.strip()}
    return bool(users) and request.headers.get("tailscale-user-login", "").strip().lower() in users


async def require_sign_in(request: Request, call_next):
    path = request.url.path
    # /brand/: the app's icon, which the sign-in page and the phone's home screen need before anyone signs in
    if path.startswith(("/static/", "/brand/")) or path in OPEN_PATHS or not _stored_password():
        return await call_next(request)
    if (_session_ok(request) or _tailscale_ok(request) or (path == "/api/export/events.ics" and _feed_key_ok(request))
            or (path == "/api/dashboard" and _dashboard_key_ok(request))):
        return await call_next(request)
    if path.startswith("/api/") or path in ("/docs", "/redoc", "/openapi.json"):
        return JSONResponse({"detail": "Sign in first"}, status_code=401)
    return RedirectResponse(f"/login?next={path}", status_code=303)


class LoginIn(BaseModel):
    password: str


class PasswordIn(BaseModel):
    current: str = ""
    new: str = ""   # empty: turn the password off


@router.get("/api/auth")
def auth_status(request: Request):
    required = _stored_password() is not None
    with closing(db()) as c:
        n = c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    signed_in = required and _session_ok(request)
    return {"required": required, "signed_in": signed_in, "sessions": n if signed_in else None}


@router.post("/api/login")
def login(body: LoginIn, request: Request, response: Response):
    who = request.client.host if request.client else "?"
    fails, locked_until = _failed.get(who, (0, 0.0))
    now = datetime.now().timestamp()
    if now < locked_until:
        raise HTTPException(429, f"Too many wrong tries. Wait {int(locked_until - now) + 1} seconds.")
    stored = _stored_password()
    if stored is None:
        return {"ok": True}
    if not _password_ok(body.password, stored):
        fails += 1
        # after 5 wrong tries in a row, wait 2 s, then 4 s, 8 s ... up to 5 minutes between tries
        _failed[who] = (fails, now + min(300, 2 ** (fails - 4)) if fails >= 5 else 0.0)
        raise HTTPException(401, "Wrong password")
    _failed.pop(who, None)
    with closing(db()) as c:
        _new_session(c, request, response)
        c.execute("DELETE FROM sessions WHERE created_at < ?", ((datetime.now(timezone.utc) - timedelta(days=SESSION_DAYS)).isoformat(),))
        c.commit()
    return {"ok": True}


@router.post("/api/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        with closing(db()) as c:
            c.execute("DELETE FROM sessions WHERE token_hash=?", (_token_hash(token),))
            c.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.put("/api/auth/password")
def set_password(body: PasswordIn, request: Request, response: Response):
    """Set, change or (new = "") remove the household password. Every other signed-in browser is signed out."""
    stored = _stored_password()
    if stored is not None and not _password_ok(body.current, stored):
        raise HTTPException(400, "The current password is wrong")
    new = body.new
    if new and len(new) < MIN_PASSWORD:
        raise HTTPException(400, f"Use at least {MIN_PASSWORD} characters")
    if len(new) > 200:
        raise HTTPException(400, "That's too long")
    with closing(db()) as c:
        c.execute("DELETE FROM sessions")
        if new:
            c.execute(
                "INSERT INTO settings (key,value) VALUES ('password_hash',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (_hash_password(new),),
            )
            _new_session(c, request, response)   # stay signed in on this browser
        else:
            c.execute("DELETE FROM settings WHERE key='password_hash'")
        c.commit()
    return {"ok": True, "required": bool(new)}


@router.post("/api/auth/sign-out-others")
def sign_out_others(request: Request):
    token = request.cookies.get(SESSION_COOKIE) or ""
    with closing(db()) as c:
        cur = c.execute("DELETE FROM sessions WHERE token_hash != ?", (_token_hash(token),))
        c.commit()
    return {"signed_out": cur.rowcount}


@router.get("/login")
def login_page():
    if _stored_password() is None:
        return RedirectResponse("/", status_code=303)
    return FileResponse(os.path.join(STATIC, "login.html"), headers={"Cache-Control": "no-cache"})
