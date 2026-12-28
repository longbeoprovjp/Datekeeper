<h1 align="center">Datekeeper</h1>

<p align="center">
  A self-hosted family calendar that also knows when the milk expires.<br>
  Your events and your food's expiry dates in one place, on one computer at home, with no cloud account.
</p>

<p align="center">
  <a href="docs/setup.md"><b>Install</b></a> ·
  <a href="docs/scanning.md"><b>Phone scanning</b></a> ·
  <a href="docs/api.md"><b>API</b></a> ·
  <a href="docs/architecture.md"><b>How it works</b></a> ·
  <a href="SECURITY.md"><b>Security</b></a> ·
  <a href="CONTRIBUTING.md"><b>Contributing</b></a> ·
  <a href="LICENSE"><b>License</b></a>
</p>

<p align="center">
  <a href="https://github.com/longbeoprovjp/Datekeeper/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/longbeoprovjp/Datekeeper/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776ab">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-SQLite-009688">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-green"></a>
</p>

![The calendar in month view](docs/screenshots/calendar.png)

## What it does

**Calendar**: Google Calendar, Canvas (including finished courses) and your own events in one place, with
month, week, hourly and list views. Your events can repeat and remind you before they start. You can also tag
events, give everyone in the house an account, and search everything at once.

**Food**: keeps track of what's in the fridge, freezer and pantry. Each item shows how much of its time is
left, and a morning reminder lists anything that needs eating soon. There's a shopping list that ticks itself off
as you add groceries, and statistics on how much food gets thrown away.

**Phone scanning**: point your phone at groceries to add them:

| | |
|---|---|
| **Barcode** | Looked up in [Open Food Facts](https://world.openfoodfacts.org/) to get the name and type. A barcode you name yourself is remembered. |
| **Expiry date** | Take a photo and the date is read off the package. Faded print gets a cleaned-up retry. |
| **No barcode** | Take a photo of fruit, vegetables or leftovers and it suggests what the food is. |

The text reading and food recognition run **on your own machine**, so photos never leave the house.

<p align="center"><img src="docs/screenshots/phone.png" alt="On a phone: calendar list, food list and the scan page reading an expiry date" width="860"></p>

![Food mode in dark theme](docs/screenshots/food.png)

## Quick start

```bash
git clone https://github.com/longbeoprovjp/Datekeeper.git datekeeper && cd datekeeper
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

Open **http://localhost:8000** on this machine, or `http://<this-machine's-ip>:8000` from another device on your
network. All data lives in one SQLite file in `data/`. The app offers a
one-minute tour the first time; it's also under **Settings &rarr; Take the tour**.

To use **scanning** from your phone, follow [docs/setup.md](docs/setup.md#phone-scanning). It covers HTTPS for
the camera, the optional text-reading and recognition installs, and adding the page to your home screen. For
**running it permanently** (systemd or Docker), see [docs/setup.md](docs/setup.md#keep-it-running).

> [!WARNING]
> Out of the box there is **no password**: anyone who can reach the app can see and change everything. You can set
> a household password under **Settings &rarr; Password**, but still keep it on your home network or a private
> network such as Tailscale, and don't expose it to the internet. See [SECURITY.md](SECURITY.md).

## Features

<details>
<summary><b>Calendar</b></summary>

- Month, Week, Hourly and List views. Each event is one tidy line coloured by its tag; long titles wrap instead of
  being cut off, and days grow to fit instead of hiding events behind "+2 more". The Hourly view opens at 7am.
- **Up next** and **Use soon** in the side window: the coming week's events and the food that needs eating first,
  side by side.
- **Google Calendar** through its private iCal link, and any other `.ics` feed.
- **Canvas** through its API, including **concluded courses**, so old assignments stay visible. Each assignment
  shows its submission status and score, with a button that opens it in Canvas. A **bell** at the top counts the
  assignments that appeared since you last opened it.
- **Your own events**: title, details, tag, who it's for, timed or all-day, over one day or several (a trip, a school
  break). Each tag gets its own colour.
- **Priority**: *urgent* events get a red mark, *routine* ones (work, school) are shown quieter and can repeat on set
  days of the week.
- **Repeating events** (every day, week, month or year, optionally until a date). Change or delete just one time,
  that time and the ones after it, or all of them, like in Google Calendar.
- **Reminders** before your events (from "when it starts" to a week before). They pop up in any open copy of the
  app, as a browser notification if you allow it, and once dismissed on one device they're gone on the others.
- **Export** your events as an `.ics` file, or a link that phone and computer calendar apps can subscribe to.
- **Select** several of your events (or every one shown) and delete them in one go.
- **Accounts** for each person; pick one to see their events plus the shared ones.
- **Filters** by type, source or tag, and **search** that ignores accents ("me" finds "Mẹ").
- Feeds re-sync every 15 minutes, or on demand.
</details>

<details>
<summary><b>Food</b></summary>

- A card for each item, grouped into Expired, Use soon and Fresh: a picture of the food, the days left in large
  type, and a bar showing how much of its time is used up.
- Enter an **expiry date** or **how many days it lasts**, and the other is worked out for you. An optional
  "use within N days of opening" limit takes over once you mark the item opened.
- Types (Produce, Dairy, Meat & fish, ...) plus your own. It remembers how long each food lasted last time and
  fills that in next time.
- **Used up** and **Tossed** keep a history instead of deleting.
- **Select** several items to mark them used up or tossed together (with Undo), restore them, delete them, put
  them on the shopping list, or **plan a meal** that uses them up (it goes on the calendar with a reminder).
- **Shopping list**, grouped by type. Adding food, in the app or on the scan page, ticks it off. Anything you
  mark used up or tossed is one tap away from the list.
- **Waste statistics**: used up vs tossed each month, what gets thrown away most, and which types.
- An **expiry calendar**, and optional "Expires: ..." markers on the main calendar.
- A **morning reminder** (06:00 by default) lists food with 20% or less of its time left. You can change the
  time and the percentage, or turn it off.
</details>

<details>
<summary><b>Phone scanning</b> (<code>/scan</code>)</summary>

- **Barcodes** from the phone camera, typed in, or from a USB or Bluetooth barcode scanner.
- **Expiry dates from a photo.** Reads "BEST BEFORE", "USE BY", "EXP", "BB", "HSD" and similar labels, and skips
  "MFG", "PACKED" and "NSX" dates, including French, Spanish and German labels and month names. Month-only
  dates count as the end of that month. Faded print gets a
  cleaned-up retry, and you can drag a box around the date to re-read just that part. If the machine can't read
  it, the cleaned-up picture helps you read it yourself.
- **Food recognition** from a photo: it picks from about 170 common foods plus every name you've typed before.
- Shows the **shopping list**, and ticks items off as you add them.
- Works as a home-screen app on iPhone and Android.

Details, accuracy figures and privacy notes: [docs/scanning.md](docs/scanning.md).
</details>

<details>
<summary><b>Look and feel</b></summary>

- Light, dark or match-your-device, an accent colour of your choice, and your own background picture.
- On phones, the side panel becomes a slide-out drawer.
- A confirmation pop-up before anything is deleted.
- An optional **household password**: every device signs in once and stays signed in.
</details>

## Project map

| Path | What's there |
|---|---|
| [`app/main.py`](app/main.py) | The web server: puts the parts below together |
| [`app/feeds.py`](app/feeds.py) · [`app/events.py`](app/events.py) · [`app/calendar.py`](app/calendar.py) | Feed syncing (Google, Canvas) · your own events and reminders · what the calendar shows, search, `.ics` export |
| [`app/food.py`](app/food.py) · [`app/shopping.py`](app/shopping.py) · [`app/scanning.py`](app/scanning.py) | Food and expiry · the shopping list · barcodes and photos |
| [`app/auth.py`](app/auth.py) · [`app/members.py`](app/members.py) · [`app/settings.py`](app/settings.py) | The household password · family members and tags · settings and background |
| [`app/store.py`](app/store.py) · [`app/util.py`](app/util.py) | The database and stored settings · small shared helpers |
| [`app/static/index.html`](app/static/index.html) | The main page: calendar, pop-ups, settings |
| [`app/static/food.js`](app/static/food.js) | Food mode and the morning reminder |
| [`app/static/scan.html`](app/static/scan.html) | The phone scanning page |
| [`app/static/login.html`](app/static/login.html) | The sign-in page (only used once a password is set) |
| [`app/dates.py`](app/dates.py) | Finds the expiry date in text read off a package |
| [`app/ocr.py`](app/ocr.py) | On-device text reading and photo clean-up (optional) |
| [`app/recognize.py`](app/recognize.py) · [`app/food_words.py`](app/food_words.py) | On-device food recognition and the foods it knows (optional) |
| [`scripts/get_models.py`](scripts/get_models.py) | Downloads the recognition model |
| [`scripts/reset_password.py`](scripts/reset_password.py) | Turns the password off if you forget it |
| [`tests/`](tests) | API and logic tests (`pytest`), and [`tests/browser/`](tests/browser) clicking through the real pages |
| [`Dockerfile`](Dockerfile) · [`docker-compose.yml`](docker-compose.yml) · [`datekeeper.service`](datekeeper.service) | Ways to keep it running |
| [`docs/`](docs) | Setup, scanning, API and architecture notes |

## Roadmap

- [x] Repeating events and reminders
- [x] Shopping list and waste statistics
- [x] A household password
- [x] Browser-level UI tests in CI
- [ ] Push notifications (reminders and the food alert) when no copy of the page is open
- [ ] Separate logins per person
- [ ] Better reading of dot-matrix and inkjet dates, using photos it got wrong

Ideas and bug reports are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits

Built with [FastAPI](https://fastapi.tiangolo.com/), [FullCalendar](https://fullcalendar.io/),
[html5-qrcode](https://github.com/mebjas/html5-qrcode), [RapidOCR](https://github.com/RapidAI/RapidOCR),
[driver.js](https://github.com/kamranahmedse/driver.js) (the tour),
[OpenAI CLIP](https://github.com/openai/CLIP) (ONNX export by [Xenova](https://huggingface.co/Xenova/clip-vit-large-patch14))
and product data from [Open Food Facts](https://world.openfoodfacts.org/) (ODbL).

## License

[MIT](LICENSE)
