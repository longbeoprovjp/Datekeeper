# How it works

[← Back to README](../README.md)

Datekeeper is a single Python process that serves a plain HTML/JavaScript front end and keeps everything in
one SQLite file. It has no build step, no separate database server and no background workers beyond one asyncio
task.

```
 phone / laptop browser                       this computer
 ┌───────────────────────┐   JSON over HTTP   ┌──────────────────────────────────────────┐
 │ index.html + food.js  │ ─────────────────▶ │ FastAPI (app/main.py + modules)          │
 │ scan.html (camera)    │ ◀───────────────── │  ├─ SQLite: data/calendar.db             │
 └───────────────────────┘                    │  ├─ feed sync loop (every 15 min)        │
                                              │  ├─ app/dates.py + app/ocr.py (RapidOCR) │
                                              │  └─ app/recognize.py (CLIP, ONNX)        │
                                              └──────────┬───────────────────────────────┘
                                                         │ outbound only
                                     Google / any .ics · Canvas API · Open Food Facts
```

## Pieces

| Piece | Choice | Why |
|---|---|---|
| Server | Python + [FastAPI](https://fastapi.tiangolo.com/) | Small, typed request checking, free `/docs` |
| Storage | SQLite, one file | Nothing to install or administer; back up by copying one file |
| Front end | Plain HTML, CSS, JavaScript + [FullCalendar](https://fullcalendar.io/) | No build step; easy to read and change |
| Feeds | `icalendar` + `recurring-ical-events`, `httpx` | Expands recurring events correctly |
| Date reading | [RapidOCR](https://github.com/RapidAI/RapidOCR) (ONNX) + OpenCV clean-up | Accurate on printed text, CPU-only, models bundled |
| Food recognition | [CLIP](https://github.com/openai/CLIP) ViT-L/14 (ONNX) | Picks from a list of names, so no training is needed |

Date reading and recognition are **optional**. Their Python imports are lazy, so a plain
`requirements.txt` install runs fine and simply doesn't offer those buttons.

## Data

| Table | Holds |
|---|---|
| `sources` | Calendar feeds: link or Canvas token, colour, tag, owner, last sync result |
| `feed_events` | A flat, searchable copy of every feed event, rebuilt on each sync |
| `local_events` | Events you added yourself, with their repeat rule, skipped times and reminder |
| `reminders_seen` | Reminders someone dismissed (so other devices don't show them again) |
| `members` | People in the household |
| `settings` | Look and feel, food reminder settings, the password hash and export key (never sent to the page) |
| `sessions` | Signed-in devices (a hash of each cookie, never the cookie itself) |
| `shopping` | The shopping list |
| `foods` | Food items: dates, place, type, opened / used / tossed |
| `food_types` | Built-in and custom types |
| `food_memory` | How long each food and type lasted last time (for pre-filling) |
| `barcodes` | What each scanned barcode is, from Open Food Facts or named by you |

New columns are added at startup when missing, so updating is just `git pull` and a restart.

## Food maths

Each item has a "bought on" date and an expiry date. Enter either the date or how many days it lasts, and the
other is worked out. If it has a "use within N days of opening" limit and you've opened it, the **earlier** of
the two dates counts, so opening never makes something last longer. An item is **Use soon** once 20% (you can
change this) or less of its intended time is left. Code: `_food_view` in [app/food.py](../app/food.py).

## Repeating events

A repeating event is one row: its first time, a rule (`daily` ... `yearly`, optionally until a day) and a list of
skipped days. The times inside the visible range are worked out on each request with `dateutil.rrule`.
Changing "this event" skips that day and saves the change as a new one-off event. "This and following" ends the
old series the day before and starts a new one. "All events" edited from a later time moves the whole series by
the same amount. Code: `_occurrences` and `update_local_event` in [app/events.py](../app/events.py).

## Tests

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Every test uses its own new, empty database, and none of them touch the internet: Open Food Facts is faked.
Tests that need the optional OCR or recognition model are skipped when those aren't installed. CI runs the
suite on Python 3.12–3.14 for every push ([.github/workflows/tests.yml](../.github/workflows/tests.yml)).

[`tests/browser/`](../tests/browser) clicks through the real pages in a real browser (adding a repeating event,
deleting one time of it, reminders, the shopping list, stats, planning a meal, the password). It starts its own
server on a throw-away database and is skipped unless Playwright is installed:

```bash
.venv/bin/pip install playwright==1.65.2 && .venv/bin/python -m playwright install chromium
.venv/bin/python -m pytest tests/browser          # PW_BROWSER=firefox to use Firefox
```
