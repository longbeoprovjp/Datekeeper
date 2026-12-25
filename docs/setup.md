# Setup

[← Back to README](../README.md)

- [Install and run](#install-and-run)
- [Connect your calendars](#connect-your-calendars)
- [Phone scanning](#phone-scanning)
- [Keep it running](#keep-it-running) (systemd · Docker)
- [Settings you can change](#settings-you-can-change)
- [Backups](#backups)

## Install and run

You need Python 3.12 or newer.

```bash
git clone https://github.com/longbeoprovjp/Datekeeper.git datekeeper && cd datekeeper
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh                      # serves on http://0.0.0.0:8000
```

Open `http://localhost:8000`, or `http://<this-machine's-ip>:8000` from another device on your network. Your
data is kept in `data/calendar.db`, which is created on first run and ignored by git.

The browser loads FullCalendar (and, on the scan page, the barcode reader) from a CDN, so devices need internet
access. The server needs internet only for calendar feeds and barcode look-ups.

## Connect your calendars

**Google Calendar**
1. In Google Calendar: *Settings → your calendar → Integrate calendar → Secret address in iCal format*.
2. In the app: *Add new → Feed URL*, paste it, give it a name and a colour.

Google's feed can lag a few hours behind.

**Canvas**
1. In Canvas: *Account → Settings → + New Access Token*.
2. In the app: *Add new → Feed URL → Type: Canvas*, then enter your school's Canvas address and the token.

Some schools turn student tokens off. If you don't see the button, this option isn't available to you.

Any other `.ics` link works the same way as Google's.

## Phone scanning

The scan page is at `/scan`, and Food mode has a **Scan with phone** button that opens it. How it works and how
accurate it is: [scanning.md](scanning.md).

### 1. Give the phone HTTPS

Phone browsers only allow the camera on `https://` pages (and on `localhost`). The simplest way to get HTTPS at
home is [Tailscale](https://tailscale.com/):

1. Install Tailscale on this computer and on your phone, and sign in on both.
2. In the Tailscale admin console, turn on **HTTPS certificates** (under *DNS*).
3. On this computer, run:
   ```bash
   tailscale serve --bg 8000
   ```
4. On the phone, open `https://<machine-name>.<your-tailnet>.ts.net/scan`.

The address only works for devices on your tailnet. To turn it off, run `tailscale serve --https=443 off`.

Without HTTPS the page still works, but you'll have to type barcodes in by hand.

### 2. Optional: reading dates and recognising food

Both run on this computer. Without them the matching buttons just don't appear.

```bash
.venv/bin/pip install -r requirements-ocr.txt     # date reading (~200 MB)
.venv/bin/python scripts/get_models.py             # food recognition model (~1.7 GB, checksum-verified)
```

Restart the app afterwards. The recognition model takes about 3 GB of RAM and loads in the background at
startup. On a laptop CPU each photo takes about 0.8 s. For a smaller machine:

```bash
.venv/bin/python scripts/get_models.py base        # ~0.6 GB, ~0.15 s per photo, less accurate
CLIP_DIR=models/clip-vit-base-patch16 ./run.sh
```

### 3. Put it on the home screen

On an **iPhone**, open the scan page in Safari, then *Share → Add to Home Screen*. On **Android**, use the
browser menu's *Install app*. Either way it then opens full screen, like an app.

## Keep it running

### systemd (Linux)

[`datekeeper.service`](../datekeeper.service) is a user service: it starts the app at boot and restarts
it if it crashes. It expects the project in `~/datekeeper`. If yours is somewhere else, edit the two paths
in the file first.

```bash
mkdir -p ~/.config/systemd/user && cp datekeeper.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now datekeeper
loginctl enable-linger "$USER"      # start at boot even when you're not logged in
```

Useful commands:
- `systemctl --user status datekeeper`, or `restart` / `stop` in place of `status`
- `journalctl --user -u datekeeper -f` to follow the log

### Docker

You need Docker with the Compose plugin. The container runs as an ordinary user (not root), keeps its data in
`./docker-data`, and listens on port **8001** by default.

```bash
mkdir -p docker-data                 # create it yourself so it isn't owned by root
docker compose up -d --build
docker compose ps                    # STATUS should say "healthy"
```

Open `http://localhost:8001`.

**Without building it yourself.** Each release publishes a ready image (amd64 and arm64) to
`ghcr.io/longbeoprovjp/datekeeper`. In `docker-compose.yml`, replace `build: .` and `image: datekeeper` with
`image: ghcr.io/longbeoprovjp/datekeeper:latest` (or a version such as `:1.0`), then `docker compose pull && docker
compose up -d`. The published image includes date reading.

- **Timezone and port:** change them with `TZ=Europe/London PORT=8000 docker compose up -d`. The default
  timezone is `America/Chicago`.
- **Optional extras:** the image includes date reading. To leave it out (saves ~200 MB), build with
  `--build-arg OCR=0`. For food recognition, run `scripts/get_models.py` on the host first. The container
  reads `./models` read-only.

> [!NOTE]
> The Docker setup is newer than the systemd one and hasn't had as much real use yet.

**Moving existing data into Docker.** Stop the other copy first, so nothing writes to the file while you copy
it:

```bash
systemctl --user stop datekeeper
cp -r data/. docker-data/ && sudo chown -R 1000:1000 docker-data
docker compose up -d
```

## Settings you can change

These are environment variables:

| Variable | Default | What it does |
|---|---|---|
| `DB_PATH` | `/data/calendar.db` (`run.sh` uses `./data/calendar.db`) | Where the database lives |
| `SYNC_MINUTES` | `15` | How often calendar feeds are re-synced |
| `CLIP_DIR` | `models/clip-vit-large-patch14` | Which food recognition model to use |
| `RECOGNIZE_WARM` | `1` | `0` waits until the first photo to load the recognition model, instead of loading it at startup |
| `OFF_URL` | Open Food Facts v2 | Barcode look-up address (for testing or a mirror) |
| `TZ`, `PORT` | `America/Chicago`, `8001` | Docker only: timezone and port |

Everything else (colours, theme, background picture, food reminder time, password, calendar export) is in the
app under **Settings**.

## Password

Under **Settings &rarr; Password** you can require a household password. Each phone or computer signs in once and
stays signed in for 6 months. The scan page on your home screen asks once too.

Forgot it? On the server, turn it off and set a new one in the app:

```bash
DB_PATH=data/calendar.db .venv/bin/python scripts/reset_password.py   # systemd / run.sh install
docker compose exec calendar python scripts/reset_password.py          # Docker
```

### Sign in with Tailscale

If you reach the app through `tailscale serve` ([phone scanning, step 1](#1-give-the-phone-https)), your own devices
can skip the password: set `HOME_CALENDAR_TAILSCALE_USERS` to your Tailscale logins, comma-separated, and restart.
`tailscale serve` tells the app who is visiting, and those logins count as signed in. Only do this when nothing but
`tailscale serve` can reach the app's port (bind it to `127.0.0.1`): a device that reaches the port directly could
claim to be anyone.

## Reminders and notifications

Event reminders and the morning food alert pop up in any open copy of the app. To get them while the tab is in
the background, press **Settings &rarr; Customize &rarr; Allow browser notifications** (it needs HTTPS, such as
your Tailscale address). New Canvas assignments are counted on the bell at the top, and notify you the same way.
Nothing is sent when no copy of the page is open; that's on the roadmap.

## Calendar export

**Settings &rarr; Export calendar** gives you your own events (with repeats and reminders) as an `.ics` file to
import anywhere, plus a link that calendar apps can subscribe to. The link only works for devices that can reach
the server, so Google Calendar's servers can't use it; import the file there instead.

## Backups

Everything is in one file. To make a safe copy while the app is running:

```bash
sqlite3 data/calendar.db ".backup 'calendar-backup.db'"
```

Treat the backup like a password: it contains your feed links and Canvas token (see [SECURITY.md](../SECURITY.md)).
