"""Click through the real pages in a real browser (Playwright), against a throw-away server and database.

Skipped unless Playwright is installed:
    pip install playwright==1.65.2 && python -m playwright install chromium
    python -m pytest tests/browser
PW_BROWSER=firefox picks another browser; APP_PYTHON runs the server with a different Python (another venv).
"""
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "DB_PATH": str(tmp_path_factory.mktemp("db") / "ui.db"), "RECOGNIZE_WARM": "0", "SYNC_MINUTES": "600"}
    proc = subprocess.Popen(
        [os.environ.get("APP_PYTHON", sys.executable), "-m", "uvicorn", "app.main:app", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/auth", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("the server didn't start")
    call(base, "PUT", "/api/settings", {"food_alarm_on": False})   # the morning food alert would cover the page
    yield base
    proc.terminate()
    proc.wait(10)


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        b = getattr(p, os.environ.get("PW_BROWSER", "chromium")).launch()
        yield b
        b.close()


@pytest.fixture()
def page(browser, server):
    ctx = browser.new_context(base_url=server, viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    pg.errors = []
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    yield pg
    assert pg.errors == [], pg.errors   # no script errors on any page, ever
    ctx.close()


def call(server, method, path, body=None):
    req = urllib.request.Request(server + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read() or b"null")


@pytest.fixture(autouse=True)
def clean(server):
    """Each test starts with no events, food or shopping list."""
    yield
    try:
        evs = call(server, "GET", "/api/events?start=2000-01-01&end=2100-01-01&kind=local")
        ids = sorted({e["extendedProps"]["localId"] for e in evs})
        if ids:
            call(server, "POST", "/api/local-events/delete", {"ids": ids})
        food = call(server, "GET", "/api/food?status=all")
        if food:
            call(server, "POST", "/api/food/bulk", {"ids": [f["id"] for f in food], "action": "delete"})
        for it in call(server, "GET", "/api/shopping"):
            call(server, "DELETE", f"/api/shopping/{it['id']}")
    except OSError:
        pass   # a test that set a password cleans up after itself


def no_alarm(page):
    """The morning food alert can pop up over everything; close it if it does."""
    page.wait_for_timeout(400)
    if page.locator("#alarmDialog[open]").count():
        page.click("#alarmClose")


# ---------- calendar ----------

def test_a_weekly_event_and_deleting_one_time(page):
    page.goto("/?view=dayGridMonth&date=2030-01-01")
    no_alarm(page)
    page.click("#openAdd")
    page.fill("#evTitle", "Swim")
    page.fill("#evStart", "2030-01-07T10:00")
    page.select_option("#evRepeat", "weekly")
    expect(page.locator("#evUntilRow")).to_be_visible()
    page.select_option("#evRemind", "30")
    page.click("#evSubmit")
    swims = page.locator(".fc-event", has_text="Swim")
    expect(swims).to_have_count(5)            # 7, 14, 21, 28 January and 4 February
    swims.nth(1).click()
    expect(page.locator("#evdBody")).to_contain_text("Repeats every week")
    expect(page.locator("#evdBody")).to_contain_text("30 minutes before")
    page.locator("#evdActions button", has_text="Delete").click()
    expect(page.locator("#scopeDialog")).to_be_visible()
    page.click("#scopeOptions [data-scope=this]")
    expect(swims).to_have_count(4)
    expect(page.locator(".fc-day[data-date='2030-01-14'] .fc-event")).to_have_count(0)


def test_an_urgent_event_gets_its_mark_and_can_be_made_routine(page):
    page.goto("/?view=dayGridMonth&date=2030-03-01")
    no_alarm(page)
    page.click("#openAdd")
    page.fill("#evTitle", "Pay rent")
    page.fill("#evStart", "2030-03-04T09:00")
    page.click("text=Urgent")
    page.click("#evSubmit")
    rent = page.locator(".fc-event", has_text="Pay rent")
    expect(rent.locator(".urgent-mark")).to_have_count(1)
    rent.click()
    expect(page.locator("#evdBody")).to_contain_text("Urgent")
    page.locator("#evdActions button", has_text="Edit").click()
    expect(page.locator("input[name=evPriority][value=high]")).to_be_checked()
    page.click("text=Routine")
    page.click("#evSubmit")
    expect(rent.locator(".urgent-mark")).to_have_count(0)
    expect(rent).to_have_class(re.compile("prio-low"))


def test_a_routine_can_repeat_on_set_days(page):
    page.goto("/?view=dayGridMonth&date=2030-04-01")
    no_alarm(page)
    page.click("#openAdd")
    expect(page.locator("#evRepeatDaysOpt")).to_be_disabled()   # not for normal events
    page.fill("#evTitle", "School")
    page.fill("#evStart", "2030-04-01T08:00")   # a Monday
    page.click("text=Routine")
    page.select_option("#evRepeat", "days")
    expect(page.locator("#evDaysRow")).to_be_visible()
    expect(page.locator("#evDays input[value='0']")).to_be_checked()   # the start's own day, to begin with
    page.click("#evDays >> text=Wed")
    page.fill("#evUntil", "2030-04-10")
    page.click("#evSubmit")
    school = page.locator(".fc-event", has_text="School")
    expect(school).to_have_count(4)   # Mon 1, Wed 3, Mon 8, Wed 10
    expect(page.locator(".fc-day[data-date='2030-04-03'] .fc-event")).to_have_count(1)
    school.first.click()
    expect(page.locator("#evdBody")).to_contain_text("Repeats every Mon, Wed")
    page.locator("#evdActions button", has_text="Edit").click()
    expect(page.locator("#evRepeat")).to_have_value("days")
    page.click("text=Normal")   # no longer routine: back to a plain weekly repeat
    expect(page.locator("#evRepeat")).to_have_value("weekly")
    expect(page.locator("#evDaysRow")).to_be_hidden()
    page.click("#evCancel")


def test_editing_this_and_following(page):
    page.goto("/?view=dayGridMonth&date=2030-01-01")
    no_alarm(page)
    page.click("#openAdd")
    page.fill("#evTitle", "Piano")
    page.fill("#evStart", "2030-01-07T16:00")
    page.select_option("#evRepeat", "weekly")
    page.click("#evSubmit")
    page.locator(".fc-day[data-date='2030-01-21'] .fc-event").click()
    page.locator("#evdActions button", has_text="Edit").click()
    page.fill("#evTitle", "Piano (new teacher)")
    page.click("#evSubmit")
    page.click("#scopeOptions [data-scope=following]")
    expect(page.locator(".fc-event", has_text="Piano (new teacher)")).to_have_count(3)   # 21, 28 Jan, 4 Feb
    expect(page.locator(".fc-day[data-date='2030-01-14'] .fc-event")).to_contain_text("Piano")


def test_a_reminder_pops_up_and_can_be_dismissed(page, server):
    soon = (datetime.now() + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M")
    call(server, "POST", "/api/local-events", {"title": "Call the dentist", "start": soon, "remind": 30})
    page.goto("/")
    expect(page.locator("#remindDialog")).to_be_visible(timeout=5000)
    expect(page.locator("#remindList")).to_contain_text("Call the dentist")
    page.click("#remindOk")
    expect(page.locator("#remindDialog")).to_be_hidden()
    page.wait_for_timeout(300)
    assert call(server, "GET", "/api/reminders")["items"] == []


def test_export_dialog_gives_a_download_and_a_link(page):
    page.goto("/")
    no_alarm(page)
    page.click("#openSettingsMenu")
    page.click("#menuExport")
    expect(page.locator("#exportUrl")).to_have_value(re.compile(r"/api/export/events\.ics\?key=.+"))
    with page.expect_download() as dl:
        page.click("#exportDownload")
    assert dl.value.suggested_filename == "datekeeper.ics"


# ---------- food ----------

def add_food(server, name, days=2, **kw):
    return call(server, "POST", "/api/food", {"name": name, "shelf_days": days, **kw})["id"]


def test_used_up_then_onto_the_shopping_list_then_ticked_by_buying_it(page, server):
    add_food(server, "Milk", 1, category="Dairy")
    add_food(server, "Bread", 3)
    page.goto("/?mode=food&foodview=list")
    no_alarm(page)
    page.click("#foodSelBtn")
    page.locator(".food-row", has_text="Milk").click()
    page.click("#foodSelUsed")
    page.locator("#toast button", has_text="Add to list").click()
    expect(page.locator("#toastText")).to_contain_text("Added 1 item to the shopping list")
    expect(page.locator("#shopCount")).to_have_text("1")
    page.click("#fvShop")
    expect(page.locator(".shop-row")).to_have_count(1)
    expect(page.locator("#shopList")).to_contain_text("Dairy")
    # buying it again (adding the food) ticks it off
    page.click("#openAdd")
    page.fill("#fdName", "milk")
    page.fill("#fdDays", "7")
    page.click("#fdSubmit")
    expect(page.locator("#toastText")).to_contain_text("Ticked Milk off the shopping list")
    expect(page.locator(".shop-row.done")).to_have_count(1)
    expect(page.locator("#shopCount")).to_be_hidden()


def test_shopping_list_by_hand(page):
    page.goto("/?mode=food&foodview=shop")
    no_alarm(page)
    page.fill("#shopName", "Eggs")
    page.fill("#shopNote", "a dozen")
    page.click("#shopForm button[type=submit]")
    expect(page.locator(".shop-row")).to_contain_text("a dozen")
    page.click(".shop-tick")
    expect(page.locator(".shop-row.done")).to_have_count(1)
    page.locator(".group-head button", has_text="Clear").click()
    expect(page.locator(".shop-row")).to_have_count(0)


def test_plan_a_meal_from_food_that_needs_using(page, server):
    add_food(server, "Spinach", 1, category="Produce")
    add_food(server, "Chicken", 1, category="Meat & fish")
    page.goto("/?mode=food&foodview=list")
    no_alarm(page)
    page.click("#foodSelBtn")
    page.click("#foodSelAll")
    page.click("#foodSelMeal")
    expect(page.locator("#mealTitle")).to_have_value(re.compile("Cook: .*(Spinach|Chicken)"))
    page.locator("#mealForm button[type=submit]").click()
    expect(page.locator("#toastText")).to_contain_text("Planned for")
    evs = call(server, "GET", "/api/events?start=2000-01-01&end=2100-01-01&kind=local")
    (meal,) = evs
    assert meal["extendedProps"]["tag"] == "Meals" and "Spinach" in meal["extendedProps"]["description"]


def test_waste_stats(page, server):
    for name, status in (("Milk", "tossed"), ("Milk", "tossed"), ("Rice", "used")):
        call(server, "POST", f"/api/food/{add_food(server, name)}/status", {"status": status})
    page.goto("/?mode=food&foodview=stats")
    no_alarm(page)
    expect(page.locator(".tile").nth(0)).to_contain_text("1")
    expect(page.locator(".tile").nth(2)).to_contain_text("67%")
    expect(page.locator(".chart svg path.tossed")).to_have_count(1)
    expect(page.locator(".hbar", has_text="Milk")).to_contain_text("2")


def test_scan_page_shows_the_shopping_list(page, server):
    call(server, "POST", "/api/shopping", {"name": "Butter"})
    page.goto("/scan")
    page.click("#shopSummary")
    expect(page.locator("#shopList")).to_contain_text("Butter")
    page.click("#noCode")
    page.fill("#fName", "Butter")
    page.fill("#fDays", "30")
    page.locator("#foodForm button[type=submit]").click()
    expect(page.locator("#recent")).to_contain_text("ticked off the list")
    expect(page.locator("#shopSummary")).to_contain_text("all done")


# ---------- password ----------

def test_password_sign_in(page, browser, server):
    page.goto("/")
    no_alarm(page)
    page.click("#openSettingsMenu")
    page.click("#menuSecurity")
    page.fill("#secNew", "kitchen42")
    page.fill("#secNew2", "kitchen42")
    page.click("#secSave")
    expect(page.locator("#secMsg")).to_contain_text("Password set")
    try:
        other = browser.new_context(base_url=server).new_page()
        other.goto("/scan")
        expect(other).to_have_url(re.compile(r"/login\?next=/scan$"))
        other.fill("#pw", "wrong-one")
        other.click("#go")
        expect(other.locator("#msg")).to_have_text("Wrong password")
        other.fill("#pw", "kitchen42")
        other.click("#go")
        expect(other).to_have_url(re.compile(r"/scan$"))
        other.context.close()
    finally:
        page.fill("#secCurrent", "kitchen42")
        page.click("#secOff")
        page.click("#confirmYes")
        expect(page.locator("#secMsg")).to_contain_text("turned off")
