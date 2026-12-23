"""Identify's first-visit and failure paths in Chromium: photos that never load say so and retry,
a failed invasive lookup stays unknown, and the intro line
over the bar. iNaturalist is stubbed."""

import re

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_www_browser as wb

browser = eb.browser
site = ib.site
CORS = {"access-control-allow-origin": "*"}
INTRO_HEIGHT = (
    "document.addEventListener('DOMContentLoaded',"
    "()=>{window.__h=document.getElementById('intro').offsetHeight;});"
)


REFOCUS = (
    "() => { const n = Date.now; Date.now = () => n() + 61000; dispatchEvent(new Event('focus')); }"
)
KEEP_PHOTOS = """() => document.querySelectorAll('#grid .ph.bad').forEach(p => {
  p.classList.remove('bad'); p.replaceChildren(new Image()); })"""
DATED = "[...document.querySelectorAll('#grid .when')].every(w => /\\d{4}-/.test(w.textContent))"


HELD = (  # retries wait in R until the test runs them
    "var T0=setTimeout;window.R=[];"
    "setTimeout=(f,ms)=>ms>=1e4&&ms<=4e5?(f.name==='missing'&&R.push(f),1):T0(f,ms)"
)


def opened(browser, base, hash_="#lvl=3", fail=None, init=None):
    """ib.open_identify, except the observations answer 429 while fail["on"] is set."""
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    if init:
        page.add_init_script(init)
    page.route(ib.WTB, lambda r: r.abort())
    page.route(
        "https://api.inaturalist.org/v1/**", lambda r: r.fulfill(json={"results": []}, headers=CORS)
    )
    eb.stub_inat(page, None)

    def observations(route):
        if fail and fail["on"]:
            route.fulfill(status=429, headers=CORS)
        else:
            route.fallback()

    page.route("https://api.inaturalist.org/v1/observations*", observations)
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_function(eb.POOL)
    page.wait_for_selector("#grid .card", state="attached")
    return page


def test_photos_say_unavailable_when_inat_fails_and_retry_recovers(browser, site):
    base, _ = site
    fail = {"on": True}
    page = opened(browser, base, fail=fail)
    page.wait_for_function("document.querySelector('#grid .card .ph.bad')")
    assert page.locator("#grid .card .ph").first.inner_text().startswith("Photo unavailable")
    assert page.locator("#grid .card .ph:not(.bad)").count() == 0
    assert "Could not load the photos" in page.inner_text("#count")
    fail["on"] = False
    page.locator("#grid .card .ph.bad button").first.click()
    page.wait_for_selector("#grid .card .ph img")
    assert page.locator("#grid .card").first.locator(".ph img").count() == 1
    page.wait_for_function(
        "!document.querySelector('#grid .card .ph.bad')"
    )  # one press, every card
    assert "Could not load" not in page.inner_text("#count")
    assert page.errors == []


def test_a_failed_invasive_lookup_stays_unknown_and_asks_again(browser, site):
    base, _ = site
    page = wb.open_row(browser, base, "#lvl=3&conf=all", meta=lambda m: {**m, "invasive": None})
    page.wait_for_function(wb.KINDS + "===2")
    asked = []

    def taxa(
        route,
    ):  # 403 fails at once; a 429 would first wait out the gate's own 5 s and 15 s retries
        asked.append(route.request.url)
        if len(asked) == 1:
            route.fulfill(status=403, headers=CORS)
        else:
            route.fallback()

    page.route("**/v1/taxa/**", taxa)
    page.get_by_role("checkbox", name="Introduced").check()
    page.wait_for_function(
        "/^Checking \\d+ species…$/.test(document.getElementById('count').textContent)"
    )
    page.wait_for_function("!document.getElementById('count').textContent.startsWith('Checking')")
    page.wait_for_function(wb.KINDS + "===1")  # the retry landed: Bombus b is the invasive one
    assert wb.looks(page) == {"Bombus b"} and len(asked) >= 2
    assert page.errors == []


def test_the_intro_is_one_line_and_opens_to_the_steps_in_both_languages(browser, site):
    base, _ = site
    page = opened(browser, base, "", init=INTRO_HEIGHT)
    intro = page.locator("#intro")
    assert intro.inner_text().split("\n") == ["Photos that need a name", "How it works"] or (
        intro.inner_text() == "Photos that need a name How it works"
    )
    # no shift as the page fills in
    assert page.evaluate("__h") == intro.evaluate("e => e.offsetHeight") > 0
    page.click("#intro summary")
    assert "count for the project" in intro.inner_text()
    assert intro.locator("a").get_attribute("href") == "terms.html"
    fr = opened(browser, base, "", init="localStorage.setItem('wtid-lang','fr');" + INTRO_HEIGHT)
    fr.click("#intro summary")
    text = fr.inner_text("#intro")
    assert "Comment ça marche" in text and "Connectez-vous" in text and "guide complet" in text


def test_a_card_with_its_photo_but_no_answer_is_asked_again_quietly(browser, site):
    base, _ = site
    fail = {"on": True}
    page = opened(browser, base, fail=fail, init=HELD)
    page.wait_for_function("R.length === 1")
    page.wait_for_load_state("networkidle")
    page.evaluate(KEEP_PHOTOS)
    page.evaluate("R[0]()")
    page.wait_for_function("R.length === 2")
    assert "Could not load" not in page.inner_text("#count")
    fail["on"] = False
    page.evaluate("R[1]()")
    page.wait_for_function(DATED)
    assert "Could not load" not in page.inner_text("#count") and page.errors == []


def test_a_photo_error_goes_when_its_cards_have_gone(browser, site):
    base, _ = site
    page = opened(browser, base, fail={"on": True}, init=HELD)
    page.wait_for_function("document.querySelector('#status').textContent.includes('Could not')")
    page.wait_for_load_state("networkidle")
    page.evaluate("document.querySelector('#grid').replaceChildren()")
    page.evaluate("R[0]()")
    assert "Could not" not in page.text_content("#status") and page.errors == []


def announced(page):
    return int(re.search(r"Trying again in (\d+) s", page.text_content("#status"))[1])


def test_a_recheck_that_answers_repairs_the_cards_and_ends_the_waits(browser, site):
    base, _ = site
    fail = {"on": True}
    page = opened(browser, base, fail=fail, init=HELD)
    for n in range(1, 4):
        page.wait_for_function("n => R.length === n", arg=n)
        page.wait_for_load_state("networkidle")
        if n < 3:
            page.evaluate("n => R[n - 1]()", n)
    assert announced(page) >= 40
    fail["on"] = False
    page.evaluate(REFOCUS)
    page.wait_for_selector("#grid .card .ph img", state="attached")
    assert page.locator("#grid .card .ph.bad").count() == 0
    assert "Could not" not in page.text_content("#status")
    page.wait_for_load_state("networkidle")
    fail["on"] = True
    page.locator("[role=tab][aria-selected=false]:visible:not([disabled])").first.click()
    page.wait_for_function("document.querySelector('#status').textContent.includes('Trying')")
    assert announced(page) <= 20 and page.errors == []


def test_a_recheck_that_answers_first_dates_a_card_with_its_photo(browser, site):
    base, _ = site
    fail = {"on": True}
    page = opened(browser, base, fail=fail, init=HELD)
    page.wait_for_function("document.querySelector('#grid .card .ph.bad')")
    page.wait_for_load_state("networkidle")
    page.evaluate(KEEP_PHOTOS)
    fail["on"] = False
    page.evaluate(REFOCUS)
    page.wait_for_function(DATED)
    assert page.errors == []


def test_a_refused_retry_is_said_again_after_giving_up(browser, site):
    base, _ = site
    page = opened(browser, base, fail={"on": True}, init=HELD)
    for n in range(1, 6):
        page.wait_for_function("n => R.length === n", arg=n)
        page.evaluate("n => R[n - 1]()", n)
    page.wait_for_function("document.querySelector('#serr').textContent.includes('not answering')")
    page.evaluate(
        "() => { window.said = []; new MutationObserver(() => said.push(serr.textContent))"
        ".observe(serr, {childList: true, characterData: true, subtree: true}); }"
    )
    page.locator("#grid .card .ph.bad button").first.click()
    page.wait_for_function("said.some(t => t.includes('not answering'))")
    assert page.errors == []


def test_a_late_photo_answer_leaves_a_newer_status_alone(browser, site):
    base, _ = site
    fail = {"on": True}
    page = opened(browser, base, fail=fail)
    page.wait_for_function("document.querySelector('#status').textContent.includes('Could not')")
    page.wait_for_load_state("networkidle")
    page.evaluate("document.querySelector('#status').textContent = '12 records'")
    fail["on"] = False
    page.locator("#grid .card .ph.bad button").first.click()
    page.wait_for_selector("#grid .card .ph img", state="attached")
    assert page.text_content("#status") == "12 records" and page.errors == []


def test_requests_refused_together_use_one_try(browser, site):
    base, _ = site
    held = "var T0=setTimeout;setTimeout=(f,ms)=>ms>=1e4&&ms<=4e5?1:T0(f,ms)"  # no retry fires
    page = opened(browser, base, fail={"on": True}, init=held)
    page.wait_for_function("document.querySelector('#grid .card .ph.bad')")
    page.wait_for_load_state("networkidle")
    tabs = page.locator("[role=tab]:visible:not([disabled])")
    assert tabs.count() > 1
    for i in range(6):
        with page.expect_response("https://api.inaturalist.org/v1/observations*"):
            tabs.nth(i % 2).click()
        page.wait_for_function("document.querySelector('#grid .card .ph.bad')")
    wait = re.search(r"Trying again in (\d+) s", page.text_content("#status"))
    assert wait and int(wait[1]) <= 20 and page.errors == []  # a second try waits 20 s or more


def test_cards_already_answered_do_not_restart_the_waits(browser, site):
    base, _ = site
    fail = {"on": False}
    page = opened(browser, base, fail=fail, init=HELD)
    page.wait_for_selector("#grid .card .ph img", state="attached")
    page.wait_for_load_state("networkidle")
    tabs = page.locator("[role=tab]:visible:not([disabled])")
    on = [tabs.nth(i).get_attribute("aria-selected") for i in range(tabs.count())].index("true")
    first, other = tabs.nth(on), tabs.nth(0 if on else 1)
    api = "https://api.inaturalist.org/v1/observations*"
    fail["on"] = True
    with page.expect_response(api):
        other.click()
    page.wait_for_function("R.length === 1")
    first.click()
    page.wait_for_selector("#grid .card .ph img", state="attached")
    other.click()
    page.wait_for_function("document.querySelector('#grid .card .ph.bad')")
    with page.expect_response(api):
        page.evaluate("R[0]()")
    page.wait_for_function("R.length === 2")
    page.wait_for_function("document.querySelector('#status').textContent.includes('Trying')")
    assert announced(page) >= 20 and page.errors == []
