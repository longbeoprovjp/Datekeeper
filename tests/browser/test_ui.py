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
    ctx.add_init_script("if (!localStorage.getItem('dk-tour')) localStorage.setItem('dk-tour', 'no')")   # no tour card, except in its tests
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


def test_an_all_day_event_over_several_days(page):
    page.goto("/?view=dayGridMonth&date=2031-01-01")
    no_alarm(page)
    page.click("#openAdd")
    page.fill("#evTitle", "Ski trip")
    page.fill("#evStart", "2031-01-07T10:00")
    page.check("#evAllDay")
    expect(page.locator("#evEndLabel")).to_have_text("Last day (optional)")
    page.fill("#evEnd", "2031-01-06")
    page.click("#evSubmit")
    expect(page.locator("#evMsg")).to_contain_text("before the first one")
    page.fill("#evEnd", "2031-01-09")
    page.click("#evSubmit")
    trip = page.locator(".fc-event", has_text="Ski trip")
    expect(trip).to_have_count(1)
    trip.click()
    expect(page.locator("#evdBody")).to_contain_text("Jan 7, 2031 to Thu, Jan 9, 2031")
    page.locator("#evdActions button", has_text="Edit").click()
    expect(page.locator("#evEnd")).to_have_value("2031-01-09")
    page.uncheck("#evAllDay")
    expect(page.locator("#evEnd")).to_have_value("2031-01-09T17:00")
    page.check("#evAllDay")
    expect(page.locator("#evEnd")).to_have_value("2031-01-09")
    page.keyboard.press("Escape")


def test_a_slow_save_does_not_close_the_next_form(page):
    page.goto("/?view=dayGridMonth&date=2032-01-01")
    no_alarm(page)
    held = []
    page.route("**/api/local-events", lambda route: held.append(route))
    page.click("#openAdd")
    page.fill("#evTitle", "First")
    page.fill("#evStart", "2032-01-07T10:00")
    page.click("#evSubmit")
    page.wait_for_timeout(200)
    page.keyboard.press("Escape")
    page.click("#openAdd")
    page.fill("#evTitle", "Second")
    held[0].continue_()
    expect(page.locator(".fc-event", has_text="First")).to_have_count(1)
    expect(page.locator("#addDialog")).to_be_visible()
    expect(page.locator("#evTitle")).to_have_value("Second")
    expect(page.locator("#evSubmit")).to_be_enabled()


def test_escape_keeps_a_late_search_answer_away(page, server):
    call(server, "POST", "/api/local-events", {"title": "Zebra day", "start": "2032-02-03", "all_day": True})
    page.goto("/")
    no_alarm(page)
    held = []
    page.route("**/api/search*", lambda route: held.append(route))
    page.fill("#searchInput", "zebra")
    page.wait_for_timeout(600)
    page.keyboard.press("Escape")
    held[0].continue_()
    page.wait_for_timeout(400)
    expect(page.locator("#searchResults")).to_be_hidden()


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


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844)])
def test_the_bell_counts_shows_and_clears_new_assignments(page, width, height):
    """The server's side is in test_news.py; here /api/news is made up."""
    page.set_viewport_size({"width": width, "height": height})
    due = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    state = {"canvas": False, "items": [], "seen": ""}

    def add(i, title):
        state["items"].insert(0, {"key": f"news-1-{i}", "found": f"2026-01-0{i}", "title": title, "start": due, "end": None, "allDay": False,
                                  "extendedProps": {"source": "Canvas", "sourceKind": "canvas", "description": "", "url": "https://school.test/a"}})

    def answer(route):
        if route.request.method == "POST":
            state["seen"] = json.loads(route.request.post_data)["upto"]
            return route.fulfill(json={"ok": True})
        items = [{**e, "unread": e["found"] > state["seen"]} for e in state["items"]]
        route.fulfill(json={"canvas": state["canvas"], "unread": sum(e["unread"] for e in items), "items": items})
    page.route("**/api/news**", answer)
    page.goto("/"); no_alarm(page)
    expect(page.locator("#bell")).to_be_hidden()                    # no Canvas calendar: no bell
    state["canvas"] = True
    add(1, "Essay <b>1</b>")
    page.evaluate("checkNews()")
    expect(page.locator("#bellBadge")).to_have_text("1")
    box = page.locator("#bell").bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= width and box["y"] < 70
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    expect(page.locator("#toast")).to_contain_text("Essay <b>1</b>")  # the page was open: told at once, as plain text
    page.click("#toastAction")
    expect(page.locator(".news-item.unread")).to_have_count(1)
    expect(page.locator("#bellBadge")).to_be_hidden()
    page.click(".news-item")
    expect(page.locator("#evdTitle")).to_have_text("Essay <b>1</b>")
    expect(page.locator("#evdActions a")).to_have_text("Open in Canvas")
    page.click("#closeEvd")
    page.click("#bell")
    expect(page.locator(".news-item")).to_have_count(1)
    expect(page.locator(".news-item.unread")).to_have_count(0)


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


def test_a_new_export_link_keeps_the_chosen_person(page, server):
    member = call(server, "POST", "/api/members", {"name": "Export Test"})["id"]
    try:
        page.goto("/")
        no_alarm(page)
        page.evaluate("id => { $('account').value = id; }", str(member))
        page.evaluate("$('menuExport').onclick()")
        expect(page.locator("#exportUrl")).to_have_value(re.compile(rf"&member={member}$"))
        old = page.input_value("#exportUrl")
        page.evaluate("window.confirmBox = async () => true; $('exportReset').onclick()")
        expect(page.locator("#exportMsg")).to_contain_text("New link made")
        assert page.input_value("#exportUrl") != old
        assert page.input_value("#exportUrl").endswith(f"&member={member}")
    finally:
        call(server, "DELETE", f"/api/members/{member}")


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


def test_undo_of_restore_keeps_the_day_it_was_tossed(page, server):
    day = (datetime.now() - timedelta(days=40)).strftime("%Y-%m-%d")
    fid = add_food(server, "Old milk", 1)
    call(server, "POST", "/api/food/bulk", {"ids": [fid], "action": "tossed", "on": day})
    page.goto("/?mode=food&foodview=list")
    no_alarm(page)
    page.select_option("#foodStatus", "all")
    page.click("#foodSelBtn")
    page.locator(".food-row", has_text="Old milk").click()
    page.click("#foodSelRestore")
    expect(page.locator("#toastText")).to_contain_text("back in stock")
    page.locator("#toast button", has_text="Undo").click()
    expect(page.locator("#toastText")).to_contain_text("Undone")
    (it,) = call(server, "GET", "/api/food?status=all")
    assert (it["status"], it["status_on"]) == ("tossed", day)


def test_a_late_suggestion_does_not_change_another_item(page, server):
    add_food(server, "Bread", 3, category="Other", place="Pantry")
    page.goto("/?mode=food&foodview=list")
    no_alarm(page)
    page.evaluate("""() => { const real = api; window.lateDone = false; window.release = null;
      api = (u, ...r) => u.includes('/food/suggest')
        ? new Promise(ok => { window.release = () => { ok({ from: 'name', category: 'Dairy', place: 'Fridge' }); window.lateDone = true; }; })
        : real(u, ...r); }""")
    page.evaluate("openFoodAdd()")
    page.fill("#fdName", "Milk")
    page.press("#fdName", "Tab")
    page.wait_for_function("window.release !== null")
    page.click("#fdCancel")
    page.evaluate("async () => startFoodEdit((await api('/api/food?status=all'))[0])")
    page.evaluate("window.release()")
    page.wait_for_function("window.lateDone")
    assert page.input_value("#fdPlace") == "Pantry"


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

PIXEL = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cf"
                      "c0000003010100c9fe92ef0000000049454e44ae426082")


def test_a_slow_photo_answer_does_not_land_on_the_next_food(page):
    waiting = []
    page.route("**/api/food/read-date**", lambda r: waiting.append(r) if r.request.method == "POST"
               else r.fulfill(json={"available": True}))
    page.goto("/scan")
    page.evaluate("showItem(null)")
    page.set_input_files("#photoInput", {"name": "milk.png", "mimeType": "image/png", "buffer": PIXEL})
    expect(page.locator("#dateMsg")).to_contain_text("Reading the date")
    for _ in range(50):
        if waiting:
            break
        page.wait_for_timeout(50)
    page.click("#cancelBtn")
    page.evaluate("showItem(null)")
    before = page.input_value("#fExp")
    waiting[0].fulfill(json={"dates": [{"date": "2031-01-02", "text": "EXP", "label": "expiry", "precision": "day", "order": None}],
                             "lines": ["EXP"], "cleaned": ""})
    page.wait_for_timeout(300)
    assert page.input_value("#fExp") == before
    assert page.locator("#dateChoices button").count() == 0
    expect(page.locator("#photoBtn")).to_be_enabled()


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


def test_a_request_in_flight_does_not_send_you_to_sign_in_while_you_set_a_password(page, server):
    page.goto("/")
    no_alarm(page)
    saving, asked = [], []
    page.route("**/api/auth/password", hold(saving))
    page.click("#openSettingsMenu")
    page.click("#menuSecurity")
    page.fill("#secNew", "kitchen42")
    page.fill("#secNew2", "kitchen42")
    page.click("#secSave")
    wait_for(page, saving)

    def refused_once(route):   # what the server says between saving the password and this page getting its sign-in
        asked.append(route)
        route.fulfill(status=401, json={"detail": "Sign in first"}) if len(asked) == 1 else route.continue_()
    page.route("**/api/news*", refused_once)
    page.evaluate("void checkNews()")
    wait_for(page, asked)
    page.unroute("**/api/auth/password")
    saving[0].continue_()
    try:
        expect(page.locator("#secMsg")).to_contain_text("Password set")
        expect(page).to_have_url(re.compile(r"/$"))
        wait_for(page, asked, 2)
    finally:
        page.request.put("/api/auth/password", data={"current": "kitchen42", "new": ""})


# ---------- the tour ----------

@pytest.mark.parametrize("width,height", [(1280, 900), (1000, 560), (390, 844)])
def test_the_tour_points_at_visible_things_and_puts_you_back(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.goto("/?mode=food")
    no_alarm(page)
    if width < 800:
        page.click("#toggleSide")
    page.click("#openSettingsMenu")
    page.click("#menuTour")
    pop, sides = page.locator(".driver-popover"), []
    for i in range(1, 7):
        expect(page.locator(".driver-popover-progress-text")).to_have_text(f"{i} of 6")
        page.wait_for_timeout(500)
        box, at = pop.bounding_box(), page.locator(".driver-active-element").bounding_box()
        assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height, i
        assert at["width"] > 0 and at["y"] < height and at["y"] + at["height"] > 0, i
        sides.append(page.evaluate("document.documentElement.dataset.mode"))
        page.click(".driver-popover-next-btn") if i % 2 else page.keyboard.press("ArrowRight")
    assert sides == ["calendar"] * 3 + ["food"] * 2 + ["calendar"]
    expect(pop).to_have_count(0)
    assert page.evaluate("document.documentElement.dataset.mode") == "food"      # back where it started
    page.evaluate("$('menuTour').click()")
    for _ in range(3):
        page.click(".driver-popover-next-btn")
    page.click(".driver-popover-prev-btn")
    expect(page.locator(".driver-popover-title")).to_have_text("Change the view")
    page.keyboard.press("Escape")
    expect(pop).to_have_count(0)


def test_the_tour_is_offered_once(browser, server):
    ctx = browser.new_context(base_url=server)
    page = ctx.new_page()
    page.goto("/?mode=calendar")
    page.wait_for_timeout(300)
    expect(page.locator("#tourcard")).to_have_count(0)          # not on links from elsewhere
    page.goto("/")
    page.click("#tourcard [data-no]")
    page.reload()
    page.wait_for_timeout(300)
    expect(page.locator("#tourcard")).to_have_count(0)
    page.evaluate("localStorage.removeItem('dk-tour')")
    page.reload()
    page.click("#tourcard [data-yes]")
    expect(page.locator(".driver-popover-title")).to_have_text("Calendar and Food")
    page.reload()
    page.wait_for_timeout(300)
    expect(page.locator("#tourcard")).to_have_count(0)
    ctx.close()


# ---------- phone scan page, with slow answers ----------

def hold(routes):
    return lambda route: routes.append(route)


def scan_page(page, **held):
    """Open /scan with some answers held back: held name -> address pattern. Returns {name: [routes]}."""
    out = {}
    for name, pattern in held.items():
        out[name] = []
        page.route(pattern, hold(out[name]))
    page.goto("/scan")
    return out


def item(code, name, category="Dairy"):
    return json.dumps({"code": code, "found": True, "name": name, "category": category, "source": "user",
                       "suggest": {"category": category, "place": "Fridge", "shelf_days": 7, "open_days": None, "basis": "name"}})


def wait_for(page, held, n=1):
    for _ in range(100):
        if len(held) >= n:
            return
        page.wait_for_timeout(30)
    raise AssertionError(f"only {len(held)} requests")


def test_scan_a_slow_lookup_does_not_replace_the_next_food(page):
    held = scan_page(page, look="**/api/food/barcode/*")["look"]
    page.fill("#code", "12345678")
    page.press("#code", "Enter")
    wait_for(page, held)
    page.click("#noCode")
    page.fill("#fName", "Leftover soup")
    held[0].fulfill(content_type="application/json", body=item("12345678", "Milk"))
    page.wait_for_timeout(200)
    expect(page.locator("#fName")).to_have_value("Leftover soup")
    expect(page.locator("#pCode")).to_have_text("No barcode")
    page.click("#cancelBtn")
    page.fill("#code", "87654321")
    page.press("#code", "Enter")
    wait_for(page, held, 2)
    held[1].fulfill(content_type="application/json", body=item("87654321", "Yogurt"))
    expect(page.locator("#fName")).to_have_value("Yogurt")


def test_scan_the_type_survives_a_slow_list_of_types(page):
    held = scan_page(page, types="**/api/food/types", look="**/api/food/barcode/*")
    page.fill("#code", "12345678")
    page.press("#code", "Enter")
    wait_for(page, held["look"])
    held["look"][0].fulfill(content_type="application/json", body=item("12345678", "Milk"))
    expect(page.locator("#fType")).to_have_value("Dairy")
    wait_for(page, held["types"])
    held["types"][0].fulfill(content_type="application/json", body='["Bakery", "Dairy", "Other"]')
    expect(page.locator("#fType option")).to_have_count(3)
    expect(page.locator("#fType")).to_have_value("Dairy")


def test_scan_a_typed_date_beats_a_late_photo(page):
    scan_page(page)
    page.click("#noCode")
    found = '{lines: ["x"], dates: [{date: "2027-03-04", label: "expiry", text: "03 04 27"}]}'
    page.evaluate(f"window.before = whenEdits; showDates({found}, false, window.before)")
    expect(page.locator("#fExp")).to_have_value("2027-03-04")     # nothing typed: filled in
    page.fill("#fExp", "2027-04-03")
    page.evaluate(f"showDates({found}, false, window.before)")
    expect(page.locator("#fExp")).to_have_value("2027-04-03")
    expect(page.locator("#dateMsg")).to_contain_text("Kept the date you typed")
    page.click("#dateChoices .chip")
    expect(page.locator("#fExp")).to_have_value("2027-03-04")
    page.evaluate(f"showDates({found.replace('expiry', 'made')}, false, whenEdits)")
    expect(page.locator("#dateMsg")).to_contain_text("Only the date it was made")


def test_scan_cancel_waits_for_a_save(page):
    held = scan_page(page, save="**/api/food")["save"]
    page.click("#noCode")
    page.fill("#fName", "Bean soup")
    page.click("#foodForm button[type=submit]")
    wait_for(page, held)
    expect(page.locator("#cancelBtn")).to_be_disabled()
    held[0].continue_()
    expect(page.locator("#scanCard")).to_be_visible()
    expect(page.locator("#recent")).to_contain_text("Bean soup")
    page.click("#noCode")
    expect(page.locator("#cancelBtn")).to_be_enabled()


def test_scan_ticks_do_not_come_back_from_an_old_answer(page, server):
    call(server, "POST", "/api/shopping", {"name": "Scan eggs"})
    page.goto("/scan")
    page.wait_for_function("typeof loadShop === 'function'")
    held = []
    page.route("**/api/shopping", lambda route: held.append(route))
    page.evaluate("void loadShop(), void loadShop()")
    wait_for(page, held, 2)
    row = '[{"id": 1, "name": "Scan eggs", "note": "", "done": %s}]'
    held[1].fulfill(content_type="application/json", body=row % "true")
    expect(page.locator("#shopSummary")).to_contain_text("all done")
    held[0].fulfill(content_type="application/json", body=row % "false")
    page.wait_for_timeout(200)
    expect(page.locator("#shopSummary")).to_contain_text("all done")


# ---------- food page, with slow answers ----------

def food_page(page, view="list", **held):
    out = scan_page(page, **held)                                  # same trick, then on to the food page
    for routes in out.values():
        routes.clear()
    page.goto(f"/?mode=food&foodview={view}")
    page.wait_for_function("typeof loadShopping === 'function' && typeof mode !== 'undefined' && mode === 'food'")
    no_alarm(page)
    return out


def test_a_double_tap_adds_food_once(page, server):
    food_page(page)
    held = []
    page.route("**/api/food", lambda route: held.append(route) if route.request.method == "POST" else route.continue_())
    page.route("**/api/food/types", lambda route: route.abort())   # the save works, the refresh after it doesn't
    page.evaluate("openFoodAdd()")
    page.fill("#fdName", "Double tap milk")
    page.fill("#fdDays", "7")
    page.evaluate("void submitFood(false), void submitFood(false)")
    wait_for(page, held)
    expect(page.locator("#fdSubmit")).to_be_disabled()
    page.wait_for_timeout(200)
    assert len(held) == 1
    held[0].continue_()
    expect(page.locator("#foodDialog")).not_to_be_visible()
    expect(page.locator(".food-row", has_text="Double tap milk")).to_have_count(1)


def test_a_slow_suggestion_leaves_your_choice_alone(page):
    food_page(page)
    held = []
    page.route("**/api/food/suggest**", lambda route: held.append(route))
    page.evaluate("openFoodAdd()")
    page.fill("#fdName", "Chicken")
    page.press("#fdName", "Tab")
    wait_for(page, held)
    page.select_option("#fdPlace", "Freezer")
    held[0].fulfill(content_type="application/json", body='{"from": "name", "category": "Other", "place": "Pantry", "shelf_days": 5, "open_days": null}')
    expect(page.locator("#fdDays")).to_have_value("5")
    expect(page.locator("#fdPlace")).to_have_value("Freezer")


def test_a_failed_removal_says_so(page, server):
    call(server, "POST", "/api/shopping", {"name": "Stubborn jam"})
    food_page(page, "shop")
    page.route("**/api/shopping/*", lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail": "disk is full"}')
               if route.request.method == "DELETE" else route.continue_())
    page.locator(".shop-row", has_text="Stubborn jam").locator(".shop-x").click()
    expect(page.locator("#toastText")).to_have_text("disk is full")
    page.wait_for_timeout(200)
    expect(page.locator("#toastText")).to_have_text("disk is full")


def test_the_shopping_list_keeps_the_newest_answer(page):
    food_page(page, "shop")
    held = []
    page.route("**/api/shopping", lambda route: held.append(route))
    row = '[{"id": 1, "name": "%s", "category": "Other", "note": "", "done": false}]'
    page.evaluate("void loadShopping(), void refreshShopCount()")
    wait_for(page, held, 2)
    held[1].fulfill(content_type="application/json", body=row % "Newest")
    expect(page.locator("#shopList")).to_contain_text("Newest")
    held[0].fulfill(content_type="application/json", body=row % "Older")
    page.wait_for_timeout(200)
    expect(page.locator("#shopList")).to_contain_text("Newest")


def test_the_saved_type_filter_and_midnight(page, server):
    add_food(server, "Filter cheese", 6, category="Dairy")
    add_food(server, "Filter apples", 6, category="Produce")
    page.goto("/")
    page.evaluate("store.set('cal.ftypeFood', 'Dairy')")
    page.route("**/api/food/types", lambda route: (time.sleep(0.4), route.continue_()))   # the list of types comes last
    page.goto("/?mode=food&foodview=list")
    expect(page.locator("#foodType")).to_have_value("Dairy")
    expect(page.locator(".food-row", has_text="Filter apples")).to_have_count(0)
    expect(page.locator(".food-row", has_text="Filter cheese")).to_have_count(1)
    page.wait_for_function("foodDay !== null")
    asked = []
    page.on("request", lambda r: asked.append(r.url) if re.search(r"/api/food\?", r.url) else None)
    page.evaluate("refreshAlarm()")
    assert not asked                                               # same day: nothing to redraw
    page.evaluate("foodDay = '2020-01-01'; refreshAlarm()")
    page.wait_for_timeout(200)
    assert len(asked) == 1
