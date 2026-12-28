"""The SQLite database (tables and migrations) and the stored settings."""

import os
import sqlite3
from contextlib import closing


DB_PATH = os.environ.get("DB_PATH", "/data/calendar.db")


FOOD_TYPES = ["Produce", "Dairy", "Meat & fish", "Bakery", "Frozen", "Pantry", "Drinks", "Leftovers", "Other"]
FOOD_PLACES = ["Fridge", "Freezer", "Pantry"]


def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    url TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#3788d8',
    ics TEXT,
    last_sync TEXT,
    last_error TEXT
);
CREATE TABLE IF NOT EXISTS members (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS local_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    start TEXT NOT NULL,
    end TEXT,
    all_day INTEGER NOT NULL DEFAULT 0
);
-- Flat, searchable copy of every feed event (rebuilt on each sync)
CREATE TABLE IF NOT EXISTS feed_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL,
    uid TEXT,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    start TEXT NOT NULL,
    end TEXT,
    all_day INTEGER NOT NULL DEFAULT 0,
    url TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_feed_events_source ON feed_events (source_id);
-- Food: items, the list of types, and what you last used for each food/type (to pre-fill durations)
CREATE TABLE IF NOT EXISTS foods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Other',
    place TEXT NOT NULL DEFAULT 'Fridge',
    bought_on TEXT NOT NULL,
    expires_on TEXT NOT NULL,
    shelf_days INTEGER NOT NULL,
    open_days INTEGER,
    opened_on TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    status_on TEXT,
    member_id INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    barcode TEXT,
    photo TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS food_types (name TEXT PRIMARY KEY, builtin INTEGER NOT NULL DEFAULT 0, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS food_memory (
    key TEXT PRIMARY KEY, category TEXT, place TEXT, shelf_days INTEGER, open_days INTEGER
);
-- What each scanned barcode is: looked up online once (source 'off'), or what you named it (source 'user')
CREATE TABLE IF NOT EXISTS barcodes (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    brand TEXT NOT NULL DEFAULT '',
    quantity TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    image TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
-- Every assignment a Canvas source has ever sent; first_seen is empty for the ones that were there from the start
CREATE TABLE IF NOT EXISTS source_news (source_id INTEGER NOT NULL, uid TEXT NOT NULL, first_seen TEXT, PRIMARY KEY (source_id, uid));
-- Reminders someone already dismissed (so other devices don't pop them up again)
CREATE TABLE IF NOT EXISTS reminders_seen (key TEXT PRIMARY KEY, seen_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS shopping (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Other',
    note TEXT NOT NULL DEFAULT '',
    done INTEGER NOT NULL DEFAULT 0,
    done_on TEXT,
    created_at TEXT NOT NULL
);
-- Signed-in browsers (only used once a password is set); the token itself is never stored, only its hash
CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, created_at TEXT NOT NULL, last_seen TEXT NOT NULL);
"""

# Columns added after a table first shipped: databases made before them get them on the next start.
ADDED_COLUMNS = {
    "sources": [
        ("kind", "TEXT NOT NULL DEFAULT 'ics'"),
        ("token", "TEXT"),
        ("items", "TEXT"),
        ("news_from", "TEXT"),       # Canvas: assignments that appear after this moment are news (the bell)
        ("tag", "TEXT"),
        ("member_id", "INTEGER"),
    ],
    "local_events": [
        ("tag", "TEXT"),
        ("member_id", "INTEGER"),
        ("repeat", "TEXT"),          # NULL (once), daily, weekly, monthly or yearly
        ("repeat_until", "TEXT"),    # last day it can happen on (NULL = forever)
        ("skip", "TEXT"),            # JSON list of days a repeat was deleted or moved ("only this one")
        ("remind", "INTEGER"),       # minutes before it to remind you (NULL = no reminder)
        ("priority", "TEXT"),        # NULL (normal), 'low' (routine) or 'high' (urgent)
        ("repeat_days", "TEXT"),     # weekly routine on set weekdays: "0,2,4" (0 = Monday); NULL = the start's weekday
    ],
}


def _add_missing_columns(c, table, columns):
    have = {r[1] for r in c.execute(f"PRAGMA table_info({table})")}
    for col, ddl in columns:
        if col not in have:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    with closing(db()) as c:
        c.executescript(SCHEMA)
        for table, columns in ADDED_COLUMNS.items():
            _add_missing_columns(c, table, columns)
        c.executemany(
            "INSERT OR IGNORE INTO food_types (name, builtin, position) VALUES (?, 1, ?)",
            [(n, i) for i, n in enumerate(FOOD_TYPES)],
        )
        c.commit()


DATA_DIR = os.path.dirname(DB_PATH)
DEFAULT_SETTINGS = {
    "accent": "#e88426",
    "theme": "auto",
    "panel_opacity": "0.85",
    "bg": "",
    "bg_mobile": "",
    "app_name": "Datekeeper",
    "icon": "",
    "food_alarm_on": "1",
    "food_alarm_time": "06:00",
    "food_alarm_pct": "20",
    "food_overlay": "0",
}


def get_settings():
    with closing(db()) as c:
        rows = c.execute("SELECT key,value FROM settings").fetchall()
    s = dict(DEFAULT_SETTINGS)
    s.update({r["key"]: r["value"] for r in rows})
    return s


SECRET_SETTINGS = {"password_hash", "feed_key", "news_seen"}


def public_settings():
    """Settings as the page sees them: never the password hash or the export key."""
    return {k: v for k, v in get_settings().items() if k not in SECRET_SETTINGS}


def set_setting(key, value):
    set_settings({key: value})


def set_settings(values):
    with closing(db()) as c:
        c.executemany(
            "INSERT INTO settings (key,value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            values.items(),
        )
        c.commit()
