"""The Leaderboard page in Chromium, with the iNaturalist API routed to stub tallies."""

import json
from urllib.parse import parse_qs, urlparse

import pytest

from what_to_id import page_identify, page_leaderboard

from . import foodweb_page
from . import test_embeddings_browser as eb

browser = eb.browser
API = "https://api.inaturalist.org/v1/**"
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
OBSERVERS = tally(
    [(1, "ann", 30), (2, "bea", 25), (7, "gus", 12), (8, "hal", 5)]
)  # each viewer's own is in it
USERS = [
    (2, "bea"),
    (3, "cy"),
    (99, "zed"),
    (98, "zedd"),
    (120, "u120"),
]  # what the login lookup can find
TOP50 = [(i, f"u{i}", 200 - i) for i in range(100, 150)]
FULL = tally(TOP50, total=1282)  # a board cut at 50


def species(n, tid, name, common=None, photo=None, rank_level=10):
    taxon = {"id": tid, "name": name, "preferred_common_name": common, "rank_level": rank_level}
    if photo:
        taxon["default_photo"] = {"square_url": photo}
    return {"count": n, "taxon": taxon}


SPECIES = {
    "total_results": 4,
    "results": [
        species(31, 53201, "Sanicula crassicaulis", "Pacific Sanicle", "https://x.test/1.jpg"),
        species(6, 7, "Carex obnupta", photo="javascript:alert(1)"),
        species(2, 8, "Omus audouini"),
        species(1, 9, "Megasporaceae", rank_level=30),
    ],
}
DEEP = tally([*TOP50, (60, "mid", 20), (99, "zed", 14)], total=1282)  # the longer list, cut too


def route(page, calls, improving=IMPROVING, mine=14, deep=None):
    def handle(r):
        u = urlparse(r.request.url)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        calls.append((u.path, q))
        if u.path.endswith("/categories"):
            cats = [
                {"category": "improving", "count": 9 if "d2" in q else mine},
                {"category": "maverick", "count": 2},
                {"category": "supporting", "count": 564},
            ]
            return r.fulfill(json={"total_results": 3, "results": cats})
        if u.path.endswith("/users/autocomplete"):
            hits = [
                {"id": i, "login": login, "icon": ICON}
                for i, login in USERS
                if login.startswith(q["q"].lower())
            ]
            return r.fulfill(json={"total_results": len(hits), "results": hits})
        if u.path.endswith("/species_counts"):
            return r.fulfill(json=SPECIES)
        if u.path.endswith("/observers") or u.path.endswith("/observations/identifiers"):
            return r.fulfill(json=OBSERVERS)
        if deep and q["category"] == "improving" and q["per_page"] == "500":
            return r.fulfill(json=deep)
        r.fulfill(json={"improving": improving, "supporting": SUPPORTING}[q["category"]])

    page.route(API, handle)


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("leaderboard-site")
    (root / page_leaderboard.PAGE_NAME).write_text(page_leaderboard.render(gap=0))
    yield from foodweb_page.serve(root, page_leaderboard.PAGE_NAME)


def open_page(browser, site, user=None, width=1300, fail=False, query="", **kw):
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.calls = []
    if user:
        session = json.dumps({"jwt": "t", "user": user})
        page.add_init_script(f"sessionStorage.setItem('wtid-inat', {json.dumps(session)})")
    if fail:
        page.route(API, lambda r: r.fulfill(status=429, json={}))
    else:
        route(page, page.calls, **kw)
    page.goto(site + query)
    return page


def cells(page, row):  # the details column holds only a button
    return page.locator("#rows tr").nth(row).locator("td:not(.x)").all_inner_texts()


def test_rows_render_in_order_with_ties_and_joined_columns(browser, site):
    page = open_page(browser, site)
    page.wait_for_function(
        "document.querySelectorAll('#rows tr').length==4 && !/…/.test(rows.textContent)"
    )
    assert [cells(page, i)[0] for i in range(4)] == ["1", "2", "2", "4"]
    assert cells(page, 0)[1:] == ["ann", "40", "30"]
    # in a cut-off list a person it does not reach gets a dash; no public maverick column
    assert cells(page, 1)[2:] == ["9", "12"]
    assert cells(page, 2)[2:] == ["9", "–"]
    assert "Maverick" not in page.inner_text("table")
    assert page.locator("#rows tr").first.locator("a").get_attribute("href") == (
        "https://www.inaturalist.org/people/ann"
    )
    assert (
        page.locator("table caption")
        .inner_text()
        .startswith("Top 50 identifiers in British Columbia")
    )
    assert page.locator("th[scope=col]").all_inner_texts() == [
        "#", "Identifier", "Improving", "Agreeing", "Details",
    ]  # fmt: skip
    first = page.calls[0]
    assert first[0].endswith("/identifications/identifiers") and first[1]["category"] == "improving"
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
    page.wait_for_function("document.querySelector('#cap').textContent.includes('to date')")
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
    page.wait_for_function("/before/.test(document.getElementById('me').textContent)")
    assert page.inner_text("#me").endswith(
        "Maverick IDs: 2. 9 improving IDs in the 30 days before."
    )  # maverick is shown on the visitor's own line only
    page.close()


def test_a_signed_in_user_off_the_board_gets_their_own_count(browser, site):
    page = open_page(browser, site, user={"id": 99, "login": "zed"}, mine=14)
    page.wait_for_function(
        "document.querySelector('#me').textContent.includes('outside the top 50')"
    )
    assert page.locator("#rows tr.me").count() == 0
    assert "You: 14 improving IDs" in page.inner_text("#me")
    assert "Maverick IDs: 2." in page.inner_text("#me")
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
    page.locator("#rows td.x button.dt").first.click()
    page.wait_for_selector("tr.more .pl li")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    for sel in (
        "#period button", "#grp", ".ck", "#who", "#find button",
        "#rows tr a", "#rows td.x button.dt", "tr.more a",
    ):  # fmt: skip
        for box in page.locator(sel).evaluate_all("e=>e.map(x=>x.getBoundingClientRect().height)"):
            assert box >= 44, sel
    page.close()


def test_a_top_row_opens_to_the_observers_it_helped_and_a_repeat_is_cached(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    btn = page.locator("#rows tr").first.locator("td.x button.dt")
    assert btn.get_attribute("aria-expanded") == "false"
    btn.click()
    page.wait_for_selector("tr.more .pl li")
    assert btn.get_attribute("aria-expanded") == "true"
    assert page.locator("tr.more .pl li").all_inner_texts() == [
        "bea 25",
        "gus 12",
        "hal 5",
    ]  # its own entry left out
    call = [c for c in page.calls if c[0].endswith("/observations/observers")][0][1]
    assert call["ident_user_id"] == "1" and call["place_id"] == "7085" and "created_d1" in call
    btn.click()
    assert page.locator("tr.more").is_hidden() and btn.get_attribute("aria-expanded") == "false"
    assert len([c for c in page.calls if c[0].endswith("/observers")]) == 1
    page.close()


def test_rows_past_the_top_ten_have_no_toggle(browser, site):
    many = tally([(i, f"u{i}", 100 - i) for i in range(1, 13)])
    page = open_page(browser, site, improving=many)
    page.wait_for_selector("#rows tr")
    assert page.locator("#rows td.x button.dt").count() == 10
    page.close()


def test_a_signed_in_visitor_can_open_who_helped_whom(browser, site):
    page = open_page(browser, site, user={"id": 2, "login": "bea"})
    page.wait_for_selector("#rows tr")
    page.click("#net summary")
    page.wait_for_function("document.querySelectorAll('#netb .pl li').length==6")
    heads = page.locator("#netb .mh b").all_inner_texts()
    assert [h.strip() for h in heads] == ["Who helped you", "Whom you helped", "Your go-to taxa"]
    assert (
        page.locator("#netb .pl li").all_inner_texts() == ["ann 30", "gus 12", "hal 5"] * 2
    )  # own entry left out
    page.close()


def test_the_who_helped_whom_box_is_hidden_signed_out(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    assert page.locator("#net").is_hidden()
    page.close()


def test_backlog_adds_the_creation_cutoff_and_all_time_disables_it(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    page.check("#bl")
    page.wait_for_function("document.querySelector('#cap').textContent.includes('waited')")
    call = [c for c in page.calls if "observation_created_d2" in c[1]][0][1]
    assert call["d1"] > call["observation_created_d2"] and call["category"] == "improving"
    page.click("#period button:text('All time')")
    assert page.locator("#bl").is_disabled() and not page.locator("#bl").is_checked()
    page.close()


def test_a_lookup_marks_a_person_on_the_board_and_keeps_the_login_in_the_address(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    page.fill("#who", "@BEA")
    page.click("#find button")
    page.wait_for_function("document.querySelector('#found').textContent.includes('before')")
    assert page.locator("#rows tr.hit").count() == 1 and "bea" in cells(page, 1)[1]
    assert page.locator("#rows .you").count() == 0  # the mark is not the visitor's own
    assert page.inner_text("#found") == (
        "bea: #2 with 9 improving IDs in the last 30 days, 564 agreeing." + BEFORE
    )
    assert page.url.endswith("?user=BEA")
    page.fill("#who", "")
    page.press("#who", "Enter")
    page.wait_for_function("!document.querySelector('#rows tr.hit')")
    assert page.inner_text("#found") == "" and "?" not in page.url
    page.close()


def test_a_shared_lookup_off_a_full_board_gets_a_ranked_row_of_its_own(browser, site):
    page = open_page(browser, site, improving=FULL, deep=DEEP, query="?user=zed")
    page.wait_for_function("/#52.*before/.test(document.querySelector('#found').textContent)")
    assert page.input_value("#who") == "zed" and page.locator("#rows tr.hit").count() == 0
    assert page.inner_text("#found") == (
        "zed: #52 with 14 improving IDs in the last 30 days, 564 agreeing. The top 50 starts at 51."
        " 9 improving IDs in the 30 days before."
    )
    assert page.locator("#foot tr.hit td").all_inner_texts() == ["52", "zed", "14", "564", ""]
    assert page.locator("table caption").inner_text().startswith("Top 50 of 1,282 identifiers")
    call = [c for c in page.calls if c[0].endswith("/categories")][0][1]
    assert call["user_id"] == "99" and call["place_id"] == "7085" and "d1" in call
    pages = [c[1]["per_page"] for c in page.calls if c[1].get("category") == "improving"]
    assert pages == ["50", "500"]  # the longer list is asked for once, and only for a lookup
    # the longer list is cut too: a person level with its last row shares that rank
    page.fill("#who", "zedd")
    page.press("#who", "Enter")
    page.wait_for_function("document.querySelector('#found').textContent.startsWith('zedd: #52')")
    assert page.locator("#foot tr.hit td").all_inner_texts() == ["52", "zedd", "14", "564", ""]
    page.fill("#who", "")
    page.press("#who", "Enter")
    page.wait_for_function("!document.querySelector('#foot tr')")
    page.close()


BEFORE = " 9 improving IDs in the 30 days before."  # the stub's count for the window before


@pytest.mark.parametrize(
    "mine, says, rank, deep_calls",
    [
        (14, " Outside the top 500. The top 50 starts at 51.", "–", 1),  # below the longer list
        (51, " Tied with the last place shown.", "50", 0),  # level with row 50, cut by the API
        (0, " The top 50 starts at 51.", "–", 0),  # no improving IDs: no list holds them
    ],
)
def test_an_off_board_lookup_states_only_what_the_lists_show(
    browser, site, mine, says, rank, deep_calls
):
    short = tally([*TOP50, (60, "mid", 20)], total=1282)
    page = open_page(browser, site, improving=FULL, deep=short, mine=mine, query="?user=zed")
    page.wait_for_function(
        f"document.querySelector('#found').textContent.endsWith({says + BEFORE!r})"
    )
    assert page.locator("#foot tr.hit td").all_inner_texts()[:3:2] == [rank, str(mine)]
    assert page.inner_text("#found").startswith(f"zed: {'#50 with ' if mine == 51 else ''}{mine} ")
    assert len([c for c in page.calls if c[1].get("per_page") == "500"
                and c[1].get("category") == "improving"]) == deep_calls  # fmt: skip
    page.close()


def test_a_looked_up_person_on_the_board_gets_their_own_agreeing_count_for_a_dash(browser, site):
    page = open_page(browser, site, query="?user=cy")
    page.wait_for_function("document.querySelector('#found').textContent.includes('agreeing')")
    page.wait_for_function("!/…/.test(rows.textContent)")
    assert cells(page, 2)[1:] == ["cy", "9", "564"] and cells(page, 1)[3] == "12"
    assert page.locator("#foot tr").count() == 0
    page.close()


def test_typing_suggests_logins_and_the_lookup_reuses_the_answer(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    page.type("#who", "zed")
    page.wait_for_function("document.querySelectorAll('#logins option').length==2")
    assert page.locator("#logins option").evaluate_all("e=>e.map(x=>x.value)") == ["zed", "zedd"]
    page.press("#who", "Enter")
    page.wait_for_function("document.querySelector('#found').textContent.startsWith('zed: 14')")
    assert len([c for c in page.calls if c[0].endswith("/users/autocomplete")]) == 1
    page.close()


def test_an_unknown_login_offers_near_misses(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    page.fill("#who", "ze")
    page.press("#who", "Enter")
    page.wait_for_selector("#found button")
    assert page.inner_text("#found").startswith(
        "No iNaturalist login “ze”. Did you mean one of these?"
    )
    assert page.locator("#found button").all_inner_texts() == ["zed", "zedd"]
    page.click("#found button:text-is('zedd')")
    assert page.evaluate("document.activeElement.id") == "who"  # focus survives the button going
    page.wait_for_function("document.querySelector('#found').textContent.startsWith('zedd: 14')")
    assert "The top 50" not in page.inner_text("#found")  # a short board has no cutoff to state
    page.fill("#who", "nobody")
    page.press("#who", "Enter")
    page.wait_for_function("document.querySelector('#found').textContent.startsWith('No iNat')")
    assert page.inner_text("#found") == "No iNaturalist login “nobody”."
    page.close()


def test_a_top_row_shows_the_taxa_its_improving_ids_named_most(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    page.select_option("#grp", index=1)
    page.wait_for_function("!/Loading/.test(document.getElementById('status').textContent)")
    page.locator("#rows tr").first.locator("td.x button.dt").click()
    page.wait_for_selector("tr.more .tl li")
    items = page.locator("tr.more .tl li")
    assert [" ".join(t.split()) for t in items.all_inner_texts()] == [
        "Pacific Sanicle 31 Needs ID",
        "Carex obnupta 6 Needs ID",
        "Omus audouini 2 Needs ID",
        "Megasporaceae 1 Needs ID",
    ]
    # scientific names at genus or below are italic; common names and families are not
    assert items.locator("span.sci").all_inner_texts() == ["Carex obnupta", "Omus audouini"]
    # each taxon hands off to its records still needing ID on the Identify page
    assert items.first.locator("a.nid").get_attribute("href") == "identify.html#taxa=53201"
    first = items.first.locator("a").first
    assert first.get_attribute("href") == "https://www.inaturalist.org/taxa/53201"
    assert first.get_attribute("title") == "Sanicula crassicaulis"
    # only https photos are shown; others get the blank tile
    assert items.nth(1).locator("img").count() == 0
    call = [c for c in page.calls if c[0].endswith("/identifications/species_counts")][-1][1]
    assert call["user_id"] == "1" and call["category"] == "improving"
    assert call["own_observation"] == "false" and call["place_id"] == "7085"
    assert call["taxon_id"] and "d1" in call
    page.close()


def test_no_improving_taxa_says_so(browser, site):
    page = open_page(browser, site)
    page.route(
        "**/identifications/species_counts**",
        lambda r: r.fulfill(json={"total_results": 0, "results": []}),
    )
    page.wait_for_selector("#rows tr")
    page.locator("#rows tr").first.locator("td.x button.dt").click()
    page.wait_for_selector("tr.more .tl li")
    assert page.locator("tr.more .tl li").inner_text().startswith("No improving IDs")
    page.close()


def test_own_and_looked_up_lines_give_the_period_before(browser, site):
    page = open_page(browser, site, user={"id": 2, "login": "bea"}, query="?user=cy")
    page.wait_for_function(
        "/9 improving IDs in the 30 days before\\./.test(document.getElementById('me').textContent)"
    )
    page.wait_for_function(
        "/in the 30 days before\\./.test(document.getElementById('found').textContent)"
    )
    prev = [q for p, q in page.calls if p.endswith("/categories") and "d2" in q]
    assert prev and all(q["d1"] < q["d2"] for q in prev)
    now = [q for p, q in page.calls if p.endswith("/categories") and "d2" not in q][0]
    assert prev[0]["d2"] < now["d1"]  # the window before ends the day before this one starts
    page.click("#period button:nth-child(2)")
    page.wait_for_function("/9 improving IDs by this date last year/.test(me.textContent)")
    page.click("#period button:nth-child(3)")
    page.wait_for_function("/You:/.test(document.getElementById('me').textContent)")
    page.wait_for_timeout(200)
    assert "before" not in page.inner_text("#me") and "last year" not in page.inner_text("#me")
    page.close()


def test_a_click_anywhere_on_a_top_row_but_its_link_opens_it(browser, site):
    page = open_page(browser, site)
    page.wait_for_selector("#rows tr")
    assert "Open a top 10 row, or look anyone up" in page.inner_text("table caption")
    tr = page.locator("#rows tr").first
    btn = tr.locator("td.x button.dt")
    assert btn.get_attribute("aria-label") == "Details for ann"
    assert btn.get_attribute("aria-controls") is None  # set once the row exists
    tr.locator("td.n.top").click()
    page.wait_for_selector("tr.more .pl li")
    assert btn.get_attribute("aria-expanded") == "true"
    assert page.locator("#" + btn.get_attribute("aria-controls")).count() == 1
    tr.locator("td.rk").click()
    assert page.locator("tr.more").is_hidden() and btn.get_attribute("aria-expanded") == "false"
    # the profile link still goes to iNaturalist and does not toggle the row
    tr.locator("td.u a").evaluate("a => a.addEventListener('click', e => e.preventDefault())")
    tr.locator("td.u a").click()
    assert btn.get_attribute("aria-expanded") == "false"
    page.close()


def test_a_looked_up_person_off_the_board_opens_like_a_top_row(browser, site):
    page = open_page(browser, site, improving=FULL, deep=DEEP, query="?user=zed")
    page.wait_for_function("/#52.*before/.test(document.querySelector('#found').textContent)")
    hit = page.locator("#foot tr.hit")
    assert hit.locator("td.rk").inner_text() == "52"
    page.wait_for_function("!document.querySelector('#found').hasAttribute('aria-busy')")
    hit.locator("td.n.top").click()
    page.wait_for_selector("tr.more .tl li")
    assert hit.locator("button.dt").get_attribute("aria-expanded") == "true"
    calls = [q for p, q in page.calls if p.endswith("/species_counts")]
    assert calls[-1]["user_id"] == "99"
    page.close()


def test_a_looked_up_person_on_the_board_past_the_top_ten_can_open(browser, site):
    page = open_page(browser, site, improving=FULL, query="?user=u120")
    page.wait_for_selector("#rows tr.hit")
    assert page.locator("#rows tr.hit button.dt").count() == 1
    assert page.locator("#rows button.dt").count() == 11
    page.close()


def test_a_looked_up_row_below_the_board_stays_in_view_until_opened(browser, site):
    page = open_page(browser, site, improving=FULL, deep=DEEP, query="?user=zed", width=390)
    page.wait_for_function("/#52.*before/.test(document.querySelector('#found').textContent)")
    page.evaluate("window.scrollTo(0, 0)")
    hit = page.locator("#foot tr.hit")
    box = hit.locator("td.u").bounding_box()
    assert (
        box["y"] + box["height"] <= page.viewport_size["height"] + 1
    )  # pinned to the bottom of the viewport, not 50 rows down
    hit.locator("button.dt").click()
    page.wait_for_selector("tr.more .tl li")
    assert hit.locator("td").first.evaluate("e => getComputedStyle(e).position") == "static"
    page.wait_for_function(
        "document.querySelector('#foot tr.hit').getBoundingClientRect().top < innerHeight"
    )
    page.close()


def test_a_named_project_is_linked_and_no_project_adds_nothing(monkeypatch):
    monkeypatch.setattr(page_identify, "INAT_PROJECT", {})
    assert (
        'id="via"' not in page_leaderboard.render()
        and "__PROJECT__" not in page_leaderboard.render()
    )
    monkeypatch.setattr(page_identify, "INAT_PROJECT", {"id": "via", "title": "IDs <from> here"})
    html = page_leaderboard.render()
    assert 'href="https://www.inaturalist.org/projects/via"' in html
    assert ">IDs &lt;from&gt; here</a> on iNaturalist." in html
