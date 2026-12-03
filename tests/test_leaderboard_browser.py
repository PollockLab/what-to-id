"""The Leaderboard page in Chromium, with the iNaturalist API routed to stub tallies."""

import json
from urllib.parse import parse_qs, urlparse

import pytest

from what_to_id import page_leaderboard

from . import foodweb_page
from . import test_embeddings_browser as eb

browser = eb.browser
API = "https://api.inaturalist.org/v1/identifications**"
ICON = "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"


def tally(rows, total=None):
    body = [
        {"user_id": i, "count": n, "user": {"id": i, "login": login, "icon": ICON}}
        for i, login, n in rows
    ]
    return {"total_results": len(body) if total is None else total, "results": body}


IMPROVING = tally(
    [(1, "ann", 40), (2, "bea", 9), (3, "cy", 9), (4, "a_very_long_login_name_indeed", 3)]
)
SUPPORTING = tally(
    [(4, "x", 500), (1, "ann", 30), (2, "bea", 12)], total=900
)  # cut off at 3 of 900
MAVERICK = tally([(1, "ann", 2)])


def route(page, calls, improving=IMPROVING, mine=14):
    def handle(r):
        u = urlparse(r.request.url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        calls.append((u.path, q))
        if "user_id" in q:
            return r.fulfill(json={"total_results": mine, "results": []})
        body = {"improving": improving, "supporting": SUPPORTING, "maverick": MAVERICK}
        r.fulfill(json=body[q["category"]])

    page.route(API, handle)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("leaderboard-site")
    (root / page_leaderboard.PAGE_NAME).write_text(page_leaderboard.render(gap=0))
    yield from foodweb_page.serve(root, page_leaderboard.PAGE_NAME)


def open_page(browser, site, user=None, width=1300, fail=False, **kw):
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.calls = []
    if user:
        session = json.dumps({"jwt": "t", "user": user})
        page.add_init_script(f"sessionStorage.setItem('wtid-inat', {json.dumps(session)})")
    if fail:
        page.route(API, lambda r: r.fulfill(status=429, json={}))
    else:
        route(page, page.calls, **kw)
    page.goto(site)
    return page


def cells(page, row):
    return page.locator("#rows tr").nth(row).locator("td").all_inner_texts()


def test_rows_render_in_order_with_ties_and_joined_columns(browser, site):
    page = open_page(browser, site)
    page.wait_for_function(
        "document.querySelectorAll('#rows tr').length==4 && !/…/.test(rows.textContent)"
    )
    assert [cells(page, i)[0] for i in range(4)] == ["1", "2", "2", "4"]
    assert cells(page, 0)[1:] == ["ann", "40", "30", "2"]
    # in a list that is whole a missing person has 0; in a cut-off list, a dash
    assert cells(page, 1)[2:] == ["9", "12", "0"]
    assert cells(page, 2)[2:] == ["9", "–", "0"]
    assert page.locator("#rows tr").first.locator("a").get_attribute("href") == (
        "https://www.inaturalist.org/people/ann"
    )
    assert (
        page.locator("table caption")
        .inner_text()
        .startswith("Top 50 identifiers in British Columbia")
    )
    assert page.locator("th[scope=col]").all_inner_texts() == [
        "#", "Identifier", "Improving", "Agreeing", "Maverick",
    ]  # fmt: skip
    first = page.calls[0]
    assert first[0].endswith("/identifiers") and first[1]["category"] == "improving"
    assert (
        first[1]["place_id"] == "7085"
        and first[1]["own_observation"] == "false"
        and "d1" in first[1]
    )
    page.close()


def test_period_and_group_change_the_query_and_a_repeat_is_cached(browser, site):
    page = open_page(browser, site)
    page.wait_for_function(
        "document.querySelectorAll('#rows tr').length==4 && !/…/.test(rows.textContent)"
    )
    n = len(page.calls)
    page.click("#period button:text('All time')")
    page.wait_for_function("document.querySelector('#cap').textContent.includes('all time')")
    page.wait_for_function("!/…/.test(rows.textContent)")
    assert "d1" not in page.calls[n][1]
    page.click("#period button:text('Last 30 days')")
    page.wait_for_function("document.querySelector('#cap').textContent.includes('last 30 days')")
    page.wait_for_function("!/…/.test(rows.textContent)")
    assert len(page.calls) == 2 * n  # the 30 day board came from the tab's cache
    page.select_option("#grp", label="Birds")
    page.wait_for_function("document.querySelector('#cap').textContent.includes('Birds')")
    assert page.calls[-1][1]["taxon_id"] == "3"
    page.close()


def test_the_signed_in_row_is_marked_and_the_mark_is_stated(browser, site):
    page = open_page(browser, site, user={"id": 2, "login": "bea"})
    page.wait_for_selector("#rows tr.me")
    assert page.locator("#rows tr.me").count() == 1 and "bea" in cells(page, 1)[1]
    assert page.locator("#rows tr.me .you").inner_text() == "You"
    assert page.inner_text("#me").startswith("You: #2 with 9 improving IDs in the last 30 days.")
    assert "1 more for the 10 in 30 days mark" in page.inner_text("#me")
    page.close()


def test_a_signed_in_user_off_the_board_gets_their_own_count(browser, site):
    page = open_page(browser, site, user={"id": 99, "login": "zed"}, mine=14)
    page.wait_for_function(
        "document.querySelector('#me').textContent.includes('outside the top 50')"
    )
    assert page.locator("#rows tr.me").count() == 0
    assert "You: 14 improving IDs" in page.inner_text("#me")
    assert "meets the 10 in 30 days mark" in page.inner_text("#me")
    page.close()


def test_signed_out_shows_no_personal_line(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    assert page.inner_text("#me") == "" and page.locator("#rows tr.me").count() == 0
    page.close()


def test_an_empty_board_says_so(browser, site):
    page = open_page(browser, site, improving=tally([]))
    page.wait_for_function(
        "document.querySelector('#status').textContent.includes('No improving IDs')"
    )
    assert page.locator("#tw").is_hidden()
    page.close()


def test_an_api_failure_shows_retry_and_retry_loads_the_board(browser, site):
    page = open_page(browser, site, fail=True)
    page.wait_for_selector("#status button")
    assert "busy" in page.inner_text("#status") and page.locator("#tw").is_hidden()
    page.unroute(API)
    route(page, page.calls)
    page.click("#status button")
    page.wait_for_selector("#rows tr")
    assert page.locator("#status button").count() == 0
    page.close()


def test_no_horizontal_overflow_and_44px_targets_at_390(browser, site):
    page = open_page(browser, site, width=390)
    page.wait_for_function(
        "document.querySelectorAll('#rows tr').length==4 && !/…/.test(rows.textContent)"
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for sel in ("#period button", "#grp", "#rows tr a"):
        for box in page.locator(sel).evaluate_all("e=>e.map(x=>x.getBoundingClientRect().height)"):
            assert box >= 44, sel
    page.close()
