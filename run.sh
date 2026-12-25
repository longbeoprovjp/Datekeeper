#!/bin/sh
cd "$(dirname "$0")" || exit 1
DB_PATH="$PWD/data/calendar.db" exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
