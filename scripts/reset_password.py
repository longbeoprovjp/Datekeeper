"""Forgot the household password? Run this on the server to turn the password off (and sign everyone out).

    DB_PATH=data/calendar.db .venv/bin/python scripts/reset_password.py

Then open the app and set a new one in Settings -> Password. With Docker:

    docker compose exec calendar python scripts/reset_password.py
"""

import os
import sqlite3
import sys

path = os.environ.get("DB_PATH") or os.path.join(os.path.dirname(__file__), "..", "data", "calendar.db")
if not os.path.exists(path):
    sys.exit(f"No database at {path}. Set DB_PATH to the calendar.db file.")
with sqlite3.connect(path) as c:
    had = c.execute("DELETE FROM settings WHERE key='password_hash'").rowcount
    c.execute("DELETE FROM sessions") if c.execute("SELECT name FROM sqlite_master WHERE name='sessions'").fetchone() else None
print("Password removed. Anyone who can reach the app can use it again until you set a new one."
      if had else "There was no password set.")
