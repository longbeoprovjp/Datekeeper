# API

[← Back to README](../README.md)

Everything the web page does goes through this JSON API, so anything you can do in the app you can also script.
All paths start with `/api`. FastAPI also serves interactive docs at **`/docs`** on your own server, with every
field and an option to try requests out.

Until a household password is set there's no authentication. Once it is, every call needs the session cookie
you get from `POST /api/login` (otherwise `401`). Read [SECURITY.md](../SECURITY.md) before putting the server
anywhere other than a private network.

## Calendar

| Method | Path | What it does |
|---|---|---|
| `GET` | `/events?start=&end=` | Events in a date range. Optional filters: `member`, `kind` (`local` / `api` / `url`), `tag`, `source` |
| `POST` · `PUT` · `DELETE` | `/local-events`, `/local-events/{id}` | Add, change or remove your own events. Optional `repeat` (`daily` / `weekly` / `monthly` / `yearly`), `repeat_until` (a date) and `remind` (minutes before; for all-day events, before 09:00). An all-day event over several days has an `end`: the day after its last one |
| `PUT` · `DELETE` | `/local-events/{id}?scope=this\|following\|all&occurrence=YYYY-MM-DD` | For a repeating event: change or delete just one time, that time and the ones after it, or all of them |
| `POST` | `/local-events/delete` | Delete several of your own events at once: `{"ids": [1, 2, 3]}` (up to 1000). Returns `{"deleted": n}` |
| `GET` · `POST` | `/sources` | List or add feeds (iCal links or Canvas) |
| `PATCH` · `DELETE` | `/sources/{id}` | Change a feed's colour, tag or owner, or remove it |
| `POST` | `/sync` | Re-sync all feeds now |
| `GET` | `/search?q=&by=keyword\|tag` | Search all events (accent-insensitive) |
| `GET` | `/tags` | Tags in use (`?scope=local` for your own events only) |
| `GET` | `/reminders` | Reminders that are due now (each with a `key`). Optional `member` |
| `GET` | `/news` | New Canvas assignments that aren't due yet, and how many are `unread`. Optional `member` |
| `POST` | `/news/seen` | `{"upto": "..."}`: the `found` time of the newest one shown; everything up to it counts as read |
| `POST` | `/reminders/dismiss` | `{"keys": [...]}`: hide those reminders on every device |
| `GET` | `/export/events.ics` | Your events as iCalendar. `download=true` to save as a file, `member` to filter |
| `GET` · `POST` | `/export/link`, `/export/link/reset` | The subscription link (with its key), or a new one |

## People and settings

| Method | Path | What it does |
|---|---|---|
| `GET` · `POST` | `/members` | List or add people |
| `PATCH` · `DELETE` | `/members/{id}` | Rename or remove someone (their items move to Everyone) |
| `GET` · `PUT` | `/settings` | Accent colour, theme, panel opacity, food reminder settings |
| `GET` · `POST` · `DELETE` | `/background` | The background picture (max 10 MB, checked to be a real image) |

## Food

| Method | Path | What it does |
|---|---|---|
| `GET` | `/food` | Inventory. Filters: `status` (`active`, `expired`, `soon`, `fresh`, `used`, `tossed`, `all`), `category`, `place`, `member`, `q` |
| `POST` | `/food` | Add an item: `name`, plus `expires_on` *or* `shelf_days`; optional `category`, `place`, `bought_on`, `open_days`, `member_id`, `notes`, `barcode` |
| `GET` · `PUT` · `DELETE` | `/food/{id}` | Read, change or remove an item |
| `POST` | `/food/{id}/open` | Mark opened (`{"opened": true}`) or not |
| `POST` | `/food/{id}/status` | `active`, `used` or `tossed` |
| `POST` | `/food/bulk` | Several items at once: `{"ids": [1, 2], "action": "used" \| "tossed" \| "active" \| "delete"}` (up to 1000). Returns `{"changed": n}` |
| `GET` | `/food/events?start=&end=` | Expiry dates as calendar events |
| `GET` | `/food/suggest?name=&category=` | Durations and place used last time for this food or type |
| `GET` · `POST` | `/food/types` | List or add types |
| `GET` | `/food/names` | Food names used before (for autocomplete) |
| `GET` | `/food/stats?months=6` | Used up vs tossed per month, `waste_pct`, `top_tossed`, `by_type`, `expired_now`. Optional `member` |
| `GET` | `/food/alarm` | Items due for the morning reminder, and whether it's time to show it |
| `POST` | `/food/alarm/dismiss` | Hide the reminder until tomorrow |

## Shopping list

| Method | Path | What it does |
|---|---|---|
| `GET` | `/shopping` | Items still to buy, then ones ticked off in the last week |
| `POST` | `/shopping` | Add `{"name", "category"?, "note"?}`. If it's already on the list you get that item back with `"added": false` |
| `POST` | `/shopping/add-many` | `{"names": [...]}`. Returns `{"added", "already"}` |
| `PATCH` · `DELETE` | `/shopping/{id}` | Tick (`{"done": true}`), rename, or remove |
| `POST` | `/shopping/clear-done` | Remove everything ticked off |

Adding food (`POST /food`) ticks off matching items (case, accents and a plural "s" don't matter) and returns
their names as `ticked`.

## Password

| Method | Path | What it does |
|---|---|---|
| `GET` | `/auth` | `{"required", "signed_in", "sessions"}` (always open) |
| `POST` | `/login`, `/logout` | Sign in with `{"password"}` (sets the cookie), or sign out |
| `PUT` | `/auth/password` | `{"current", "new"}`: set, change, or with `"new": ""` turn off. Signs out other devices |
| `POST` | `/auth/sign-out-others` | Sign out every other device |

## Scanning

| Method | Path | What it does |
|---|---|---|
| `GET` | `/food/barcode/{code}` | Look up a barcode (6–14 digits): your own table first, then Open Food Facts. `?refresh=true` asks Open Food Facts again |
| `GET` | `/food/read-date` | `{"available": bool}`: whether date reading is installed |
| `POST` | `/food/read-date?order=MDY\|DMY` | Multipart `file` (a photo). Returns ranked `dates`, the text `lines` it read, and a `cleaned` picture (data URL) |
| `GET` | `/food/recognize` | `{"available": bool}`: whether food recognition is installed |
| `POST` | `/food/recognize` | Multipart `file`. Returns the top `matches`, each with `name`, `category`, `score` and pre-fill `suggest` |

Photos can be JPEG, PNG, WebP or GIF, up to 15 MB. They're processed in memory and never saved.

## Examples

```bash
# add a carton of milk that lasts 7 days
curl -X POST localhost:8000/api/food -H 'Content-Type: application/json' \
     -d '{"name": "Milk", "category": "Dairy", "place": "Fridge", "shelf_days": 7}'

# what's about to go off?
curl 'localhost:8000/api/food?status=soon'

# read the date on a photo
curl -F file=@label.jpg localhost:8000/api/food/read-date
```
