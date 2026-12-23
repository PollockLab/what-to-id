"""IDs made on iNaturalist's own Identify page from a batch link join the project: the link leaves
a receipt, and a sweep adds what was identified after it"""

import json
import time
from datetime import UTC, datetime

from . import test_embeddings_browser as eb
from . import test_identify_batches_browser as batches
from . import test_pollination_post_ids as pollination
from .foodweb_page import ALL_SOURCES

browser = eb.browser
project_site = pollination.project_site
identify_site = batches.project_site
SIGNED_IN = pollination.SIGNED_IN
HOUR = 3600 * 1000
NOW = int(time.time() * 1000)


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, UTC).isoformat()


def idents(t, login="tester", current=True):
    return {
        "identifications": [{"created_at": iso(t), "current": current, "user": {"login": login}}]
    }


def observed(sent):
    """A batch sent at `sent`: 11 identified 1 h after, 12 1 h before, 13 25 h after"""
    return [
        {"id": 11, **idents(sent + HOUR)},
        {"id": 12, **idents(sent - HOUR)},
        {"id": 13, **idents(sent + 25 * HOUR)},
    ]


def sweep_page(
    browser, site, receipts, signed_in=True, nofile=False, results=None, status=200, later=None
):
    """A food web page opened with receipts in storage, iNaturalist stubbed before it loads.
    `later` answers the second and later queries; its page has a fake clock (page.clock)."""
    page = browser.new_page()
    page.errors, page.queries, page.adds = [], [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    if later is not None:
        page.clock.install()
    page.route("https://script.google.com/**", lambda r: r.fulfill(json={}))

    def answer(route):
        page.queries.append(route.request.url)
        asked = route.request.url.split("id=")[1].split("&")[0].split(",")
        source = later if later is not None and len(page.queries) > 1 else results
        found = [o for o in source or observed(NOW - 2 * HOUR) if str(o["id"]) in asked]
        route.fulfill(status=status, json={"results": found})

    def add(route):
        page.adds.append(json.loads(route.request.post_data)["observation_id"])
        route.fulfill(json={})

    page.route("https://api.inaturalist.org/v2/observations*", answer)
    page.route("https://api.inaturalist.org/v1/projects/via/add", add)
    page.add_init_script(ALL_SOURCES)
    page.add_init_script(  # how each question to iNaturalist treats the browser's kept answers
        "var f=fetch;window.__kept=[];fetch=function(u,o){"
        "if(String(u).indexOf('/v2/observations')>0)__kept.push(o&&o.cache);"
        "return f.apply(this,arguments);}"
    )
    if signed_in:
        page.add_init_script(SIGNED_IN)
    if nofile:
        page.add_init_script("localStorage.setItem('wtid-inat-nofile', '1')")
    page.add_init_script(
        f"localStorage.setItem('wtid-receipts', {json.dumps(json.dumps(receipts))})"
    )
    page.goto(site.replace("pollination.html", "predation.html"))
    page.wait_for_function("window.__food && window.__text")
    return page


def receipt(ids=(11, 12, 13), ago=2 * HOUR, by=None):
    return {"t": NOW - ago, "ids": list(ids), **({"u": by} if by else {})}


def left(page):
    return page.evaluate("JSON.parse(localStorage.getItem('wtid-receipts')||'[]')")


def test_an_observation_identified_after_the_send_joins_the_project(browser, project_site):
    page = sweep_page(browser, project_site, [receipt(by="tester")])
    page.wait_for_timeout(4000)
    assert page.adds == [11]
    assert len(page.queries) == 1 and "ident_user_id=tester" in page.queries[0]
    assert "not_in_project=via" in page.queries[0] and "id=11,12,13&" in page.queries[0]
    assert page.evaluate("__kept") == ["no-store"]  # a kept "none yet" would hide an ID made since
    assert left(page)[0]["ids"] == [12, 13]  # not counted: kept until the receipt expires
    page.click("#acct summary")
    assert "1 ID from iNaturalist added to the project" in page.inner_text("#acct .acctp")
    assert page.errors == []


def test_an_id_the_search_missed_is_added_by_one_follow_up_sweep(browser, project_site):
    late = [{"id": 11, **idents(NOW - HOUR)}]
    page = sweep_page(browser, project_site, [receipt([11])], results=[{"id": 11}], later=late)
    page.wait_for_function("window.__kept.length === 1")
    page.clock.run_for(10_000)
    assert page.adds == [] and len(page.queries) == 1  # not yet: the timer waits 2 minutes
    page.clock.run_for(2 * 60_000)
    page.wait_for_function("window.__kept.length === 2")
    page.wait_for_function("localStorage.getItem('wtid-receipts') === '[]'")  # the answer is in
    page.clock.run_for(10_000)
    page.wait_for_timeout(300)
    assert page.adds == [11] and left(page) == [] and page.errors == []


def test_a_follow_up_sweep_that_finds_nothing_does_not_ask_again(browser, project_site):
    page = sweep_page(
        browser, project_site, [receipt([11])], results=[{"id": 11}], later=[{"id": 11}]
    )
    page.wait_for_function("window.__kept.length === 1")
    page.clock.run_for(3 * 60_000)
    page.wait_for_function("window.__kept.length === 2")
    page.clock.run_for(30 * 60_000)  # no third query without a load, sign in or return to the tab
    page.wait_for_timeout(300)
    assert len(page.queries) == 2 and page.adds == [] and page.errors == []
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function("window.__kept.length === 3")  # a real trigger asks again


def test_an_observation_identified_before_the_send_is_not_added(browser, project_site):
    page = sweep_page(browser, project_site, [receipt([12])])
    page.wait_for_timeout(4000)
    assert len(page.queries) == 1 and page.adds == [] and left(page)[0]["ids"] == [12]
    page.click("#acct summary")
    assert "from iNaturalist" not in page.inner_text("#acct .acctp")


def test_an_observation_identified_a_day_after_the_send_is_not_added(browser, project_site):
    page = sweep_page(browser, project_site, [receipt([13])])
    page.wait_for_timeout(4000)
    assert len(page.queries) == 1 and page.adds == [] and left(page)[0]["ids"] == [13]


def test_another_identifiers_or_a_withdrawn_id_does_not_count(browser, project_site):
    t = NOW - 2 * HOUR
    answers = [
        {"id": 11, **idents(t + HOUR, login="other")},
        {"id": 12, **idents(t + HOUR, current=False)},
    ]
    page = sweep_page(browser, project_site, [receipt([11, 12])], results=answers)
    page.wait_for_timeout(4000)
    assert len(page.queries) == 1 and page.adds == []


def test_a_batch_opened_by_another_login_is_left_for_them(browser, project_site):
    page = sweep_page(browser, project_site, [receipt(by="other")])
    page.wait_for_timeout(1000)
    assert page.queries == [] and page.adds == [] and left(page)[0]["ids"] == [11, 12, 13]


def test_with_the_opt_out_ticked_nothing_is_queried_or_added(browser, project_site):
    page = sweep_page(browser, project_site, [receipt()], nofile=True)
    page.wait_for_timeout(4000)
    assert page.queries == [] and page.adds == [] and left(page)[0]["ids"] == [11, 12, 13]


def test_signed_out_keeps_the_receipt_and_the_sweep_runs_after_sign_in(browser, project_site):
    page = sweep_page(browser, project_site, [receipt()], signed_in=False)
    assert page.inner_text("#acct .acctn") == "Sign in to count the batch you opened"
    assert page.get_attribute("#acct .acctn", "role") == "status"
    page.wait_for_timeout(500)
    assert page.queries == [] and left(page)[0]["ids"] == [11, 12, 13]
    page.evaluate(SIGNED_IN + ";document.dispatchEvent(new Event('wtid-account'))")
    page.wait_for_timeout(4000)
    assert page.adds == [11] and len(page.queries) == 1 and page.errors == []


def test_a_receipt_older_than_a_week_is_dropped_without_a_request(browser, project_site):
    page = sweep_page(browser, project_site, [receipt(ago=8 * 24 * HOUR)])
    page.wait_for_timeout(500)
    assert page.queries == [] and left(page) == []


def test_with_no_receipts_nothing_is_requested(browser, project_site):
    page = sweep_page(browser, project_site, [])
    page.wait_for_timeout(500)
    assert page.queries == [] and page.adds == []
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_timeout(300)
    assert page.queries == [] and page.errors == []


def test_a_failed_query_changes_nothing_and_says_nothing(browser, project_site):
    page = sweep_page(browser, project_site, [receipt()], status=500)
    page.wait_for_timeout(4000)
    assert len(page.queries) == 1 and page.adds == [] and left(page)[0]["ids"] == [11, 12, 13]
    page.click("#acct summary")
    assert "from iNaturalist" not in page.inner_text("#acct .acctp") and page.errors == []


def test_clicking_a_batch_link_on_the_identify_page_writes_a_receipt(browser, identify_site):
    page = batches.open_batches(browser, identify_site, "")
    page.wait_for_selector("#go[href]")
    assert "count for the project" in page.text_content("#intro")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    href = page.get_attribute("#go", "href")
    ids = [int(i) for i in href.split("&id=")[1].split(",")]
    page.evaluate(
        "document.querySelector('#go').addEventListener('click', e => e.preventDefault())"
    )
    page.click("#go")
    (r,) = left(page)
    assert r["ids"] == ids and abs(r["t"] - time.time() * 1000) < 60_000 and r.get("u") is None
    page.evaluate(SIGNED_IN)
    page.click("#go")
    assert left(page)[1]["u"] == "tester" and page.errors == []
