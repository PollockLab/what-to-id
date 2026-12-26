"""Photo search on the national page in Chromium: a picked province is searched, not filtered out
of the first cards; Show more extends the list in place; the address carries both."""

import functools
import http.server
import threading
import time
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from what_to_id import atlas_search_page, page_nav

from .atlas_index_fixture import write_fixture
from .test_atlas_search_browser import RangeHandler, card_ids, stub_inat
from .test_atlas_search_browser import browser as browser_fixture
from .test_atlas_search_province import write_map

browser = browser_fixture  # the module-scoped Chromium, shared with the photo-search tests
NWT = "Northwest Territories"
NAMES = ["Ontario", "Quebec", "Unknown", NWT]


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """The Canada build beside a map page whose records are the index's, a third per name, and the
    BC build of the same index under bc/."""
    pytest.importorskip("faiss")
    root = tmp_path_factory.mktemp("atlas-province-site")
    ref = write_fixture(root / "atlas")
    ids = np.sort(
        np.concatenate([np.fromfile(f, "<u4") for f in sorted((root / "atlas").glob("*.ids.u32"))])
    )
    code = np.arange(len(ids)) % 3
    code[2::6] = 3  # half of the last third
    write_map(root, ids, code, [400] * len(ids), NAMES)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(atlas_search_page, "PLACE_ID", 6712)
        atlas_search_page.build(root, data_url="atlas/")
    atlas_search_page.build(root / "bc", data_url="../atlas/")
    for folder in (root, root / "bc"):
        for page in ("explore.html", *page_nav.OPTIONAL):  # the header menu probes these
            (folder / page).write_text("")
    handler = functools.partial(RangeHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield (
        f"http://127.0.0.1:{server.server_port}",
        ref,
        {n: set(ids[code == k]) for k, n in enumerate(NAMES)},
    )
    server.shutdown()


@pytest.fixture
def open_page(browser, site):
    base, ref, _ = site
    contexts = []

    def opener(path="search.html", width=1280, fail=0, **context):
        ctx = browser.new_context(viewport={"width": width, "height": 900}, **context)
        contexts.append(ctx)
        page = ctx.new_page()
        page.errors, page.got = [], []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: page.got.append(r.url) if r.url.startswith(base) else None)
        page.route("**/*goatcounter*/**", lambda r: r.abort())
        page.add_init_script(  # "a frog" is another query, and slow to encode
            "window.AtlasEncoderOverride = {encode: async t => { if (!/frog/.test(t)) "
            f"return Float32Array.from({ref['queries'][0]}); "
            "await new Promise(r => setTimeout(r, 1500)); "
            f"return Float32Array.from({ref['queries'][1]}); }}}};"
        )
        page.stub = stub_inat(page, ref)
        page.asked = []  # when each iNaturalist observations request left, and the one to fail

        def observations(route):
            page.asked.append(time.monotonic())
            if len(page.asked) == fail:
                route.fulfill(status=500, headers={"access-control-allow-origin": "*"})
            else:
                route.fallback()

        page.route("https://api.inaturalist.org/v1/observations*", observations)
        page.goto(f"{base}/{path}")
        page.wait_for_selector(".card")
        return page

    opener.base = base
    yield opener
    for ctx in contexts:
        ctx.close()


def cards(page, n):
    page.wait_for_function(f"document.querySelectorAll('.card').length >= {n}")
    return card_ids(page)


def test_a_picked_province_is_searched_before_the_cut(open_page, site):
    _, _, prov = site
    page = open_page("search.html#q=a+bird")
    everywhere = card_ids(page)
    assert page.locator("#count").inner_text() == "The closest 200 photos. The list stops at 2,000."
    assert page.locator("label[for=prov]").inner_text() == "Province or territory"
    assert page.locator("#prov option").all_inner_texts() == [
        "All of Canada",
        "Ontario",
        "Quebec",
        NWT,
    ]
    assert not [u for u in page.got if "search-prov" in u]  # nothing more for an untouched page
    page.select_option("#prov", "Quebec")
    page.wait_for_function("location.hash === '#q=a+bird&prov=Quebec'")
    page.wait_for_function("document.getElementById('count').textContent.startsWith('Quebec:')")
    there = card_ids(page)
    # 200 of Quebec's records, where a filter over the first 200 would leave about a third
    assert set(there) <= prov["Quebec"] and len(there) >= 195
    assert len([i for i in everywhere if i in prov["Quebec"]]) < 120
    assert len([u for u in page.got if "search-prov" in u]) == 1
    # the file is read once: back to Canada and to Quebec again asks for nothing
    page.select_option("#prov", "")
    page.wait_for_function("location.hash === '#q=a+bird'")
    page.wait_for_function("document.getElementById('count').textContent.startsWith('The')")
    assert card_ids(page) == everywhere
    page.select_option("#prov", "Quebec")
    page.wait_for_function("document.getElementById('count').textContent.startsWith('Quebec:')")
    assert card_ids(page) == there and len([u for u in page.got if "search-prov" in u]) == 1
    assert page.errors == []


SPY = """Object.defineProperty(window, 'AtlasSearchIndex', {configurable: true, set(v) {
  const open = v.open; window.probes = [];
  v.open = async (...a) => { const i = await open(...a), s = i.search;
    i.search = (q, o) => { window.probes.push(o.nprobe || 0); return s.call(i, q, o); };
    return i; };
  Object.defineProperty(window, 'AtlasSearchIndex', {value: v, writable: true}); }});"""


@pytest.mark.parametrize(
    "address, probes",
    [("&prov=Northwest+Territories", 192), ("&prov=Quebec", 0), ("", 0)],
)
def test_the_northwest_territories_read_more_lists(open_page, address, probes):
    """A sentence of two subjects, one subject, then the picked photos: every way to a search."""
    page = open_page("search.html#q=a+bird")
    page.add_init_script(SPY)
    for q, n in (("a+bird", 1), ("a+bird+eating+a+moth", 3)):
        page.goto("about:blank")
        page.goto(open_page.base + "/search.html#q=" + q + address)
        page.wait_for_selector(".card")
        assert page.evaluate("probes") == [probes] * n
    page.locator(".card .pick input").first.click()
    page.locator("#again").click()
    page.wait_for_function("probes.length === 4")
    assert page.evaluate("probes") == [probes] * 4
    assert page.errors == []


def test_show_more_adds_cards_under_the_ones_there_and_the_link_reopens_them(open_page, site):
    _, _, prov = site
    page = open_page("search.html#q=a+bird&prov=Ontario")
    first = card_ids(page)
    page.evaluate("document.querySelector('.card').dataset.kept = '1'")
    asked = len(page.got)
    page.locator("#morebtn").click()
    more = cards(page, 390)
    assert (
        more[: len(first)] == first and len(set(more)) == len(more) and set(more) <= prov["Ontario"]
    )
    assert page.evaluate("document.querySelector('.card').dataset.kept") == "1"  # not redrawn
    assert page.evaluate("location.hash") == "#q=a+bird&prov=Ontario&depth=400"
    assert page.locator("#count").inner_text().startswith("Ontario: the closest 400 photos.")
    # the next 200 cost one iNaturalist request for their details and nothing from the index
    assert [len(c) for c in page.stub["calls"]] == [200, 200] and len(page.got) == asked
    again = open_page("search.html#q=a+bird&prov=Ontario&depth=400")
    assert cards(again, 390) == more
    # the list ends where the province's records do, and the button goes with it
    page.locator("#morebtn").click()
    cards(page, 590)
    page.locator("#morebtn").click()
    page.wait_for_function("document.getElementById('morebtn').hidden")
    total = len(prov["Ontario"])
    assert page.locator("#count").inner_text() == (
        f"Ontario: the closest {total} photos. The list stops at {total}."
    )
    # a new search starts at 200 again
    page.fill("#q", "a frog")
    page.press("#q", "Enter")
    page.wait_for_function("location.hash === '#q=a+frog&prov=Ontario'")
    assert page.errors == [] and again.errors == []


def test_french_names_the_control_and_the_count(open_page, site):
    page = open_page("search.html?lang=fr#q=a+bird&prov=Quebec")
    assert page.locator("label[for=prov]").inner_text() == "Province ou territoire"
    assert page.locator("#prov option").all_inner_texts() == [
        "Tout le Canada",
        "Ontario",
        "Québec",
        "Territoires du Nord-Ouest",
    ]
    assert page.locator("#prov").input_value() == "Quebec"
    assert page.locator("#count").inner_text() == (
        f"Québec : les 200 photos les plus proches. La liste s’arrête à {len(site[2]['Quebec'])}."
    )
    assert page.locator("#morebtn").inner_text() == "Afficher 200 de plus"
    assert page.errors == []


def test_the_bc_page_has_no_province_control_and_ignores_one_in_the_address(open_page):
    page = open_page("bc/search.html#q=a+bird&prov=Quebec")
    assert page.locator("#prov").count() == 0 and page.locator("#prow").count() == 0
    assert page.locator("#count").inner_text() == "The closest 200 photos. The list stops at 2,000."
    assert not [u for u in page.got if "search-prov" in u]
    assert page.errors == []


def test_new_controls_are_44px_on_a_phone_and_nothing_overflows(open_page):
    page = open_page("search.html#q=a+bird&prov=Ontario", width=390, has_touch=True, is_mobile=True)
    assert page.evaluate("matchMedia('(pointer:coarse)').matches")
    for selector in ("#prov", "#morebtn"):
        assert page.locator(selector).bounding_box()["height"] >= 44
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert page.errors == []


ACTIVE = "document.activeElement"


@pytest.mark.parametrize("lang", ["", "?lang=fr"])
def test_show_more_by_keyboard_lands_on_the_first_new_card(open_page, lang):
    page = open_page(f"search.html{lang}#q=a+bird&prov=Ontario")
    before = len(card_ids(page))
    page.focus("#morebtn")
    page.keyboard.press("Enter")
    cards(page, 390)
    where = f"[...document.querySelectorAll('.card')].indexOf({ACTIVE}.closest('.card'))"
    assert page.evaluate(where) == before
    page.keyboard.press("Tab")  # and on through that card, not back to the top of the page
    assert page.evaluate(where) == before
    assert page.errors == []


def test_show_more_that_adds_no_card_keeps_the_keyboard_on_the_button(open_page):
    page = open_page("search.html#q=a+bird&prov=Ontario")
    page.evaluate("location.hash = '#q=a+bird&keep=47170:Fungi&prov=Ontario'")
    page.wait_for_function("document.querySelectorAll('.card').length < 2")
    page.focus("#morebtn")
    page.keyboard.press("Enter")
    page.wait_for_function("location.hash.endsWith('depth=400')")
    page.wait_for_function(f"{ACTIVE} === document.getElementById('morebtn')")
    assert page.errors == []


def test_two_quick_presses_of_show_more_ask_inaturalist_once(open_page):
    page = open_page("search.html#q=a+bird&prov=Ontario")
    page.evaluate("var b = document.getElementById('morebtn'); b.click(); b.click();")
    cards(page, 390)
    page.wait_for_timeout(300)
    assert [len(c) for c in page.stub["calls"]] == [200, 200]
    assert page.evaluate("location.hash") == "#q=a+bird&prov=Ontario&depth=400"


@pytest.mark.parametrize("prov", ["Unknown", "Outside+Canada", "ontario", "Ontario%2CQuebec", "x"])
def test_a_province_the_page_cannot_apply_stays_in_the_address_and_is_named(open_page, prov):
    page = open_page(f"search.html#q=a+bird&prov={prov}")
    held = "Kept for the other views, not applied here: Where."
    page.wait_for_function(
        f"(document.getElementById('site-held') || {{}}).textContent === '{held}'"
    )
    assert page.locator("#prov").input_value() == ""
    assert page.locator("#count").inner_text().startswith("The closest 200 photos.")
    page.fill("#q", "a frog")
    page.press("#q", "Enter")
    page.wait_for_function(f"location.hash === '#q=a+frog&prov={prov}'")
    # one it can apply takes its place, and is the page's own
    page.wait_for_function("document.getElementById('rh').textContent.includes('a frog')")
    page.select_option("#prov", "Ontario")
    page.wait_for_function("location.hash === '#q=a+frog&prov=Ontario'")
    page.wait_for_function("document.getElementById('site-held').hidden")
    page.select_option("#prov", "")
    page.wait_for_function("location.hash === '#q=a+frog'")
    assert page.errors == []


def test_a_deep_link_spaces_its_requests_and_shows_no_similarity_past_the_rescored(open_page):
    page = open_page("search.html#q=a+bird&prov=Ontario&depth=600")
    assert page.locator("#morebtn").is_disabled()  # the rest is on its way
    cards(page, 590)
    page.wait_for_function("!document.getElementById('morebtn').disabled")
    assert [len(c) for c in page.stub["calls"]] == [200, 200, 200]
    assert all(b - a >= 1 for a, b in zip(page.asked, page.asked[1:], strict=False))
    lines = page.evaluate(
        "[...document.querySelectorAll('.card .body > span:last-of-type')].map(e => e.textContent)"
    )
    scores = [float(t.split("Similarity ")[1]) for t in lines if "Similarity" in t]
    assert 480 <= len(scores) <= 500 and scores == sorted(scores, reverse=True)
    assert all("Similarity" not in t and t.startswith("#") for t in lines[len(scores) :])
    assert page.evaluate("location.hash") == "#q=a+bird&prov=Ontario&depth=600"
    assert page.errors == []


def test_a_deep_link_whose_later_request_fails_keeps_its_cards_and_can_go_on(open_page):
    page = open_page("search.html#q=a+bird&prov=Ontario&depth=600", fail=3)
    page.wait_for_function("document.getElementById('status').textContent.includes('went wrong')")
    assert 390 <= len(card_ids(page)) <= 400
    assert page.evaluate("location.hash") == "#q=a+bird&prov=Ontario&depth=400"
    assert page.locator("#count").inner_text().startswith("Ontario: the closest 400 photos.")
    page.locator("#morebtn").click()
    assert len(set(cards(page, 590))) >= 590


def test_show_more_leaves_focus_that_moved_on_while_it_loaded(open_page):
    page = open_page("search.html#q=a+bird&prov=Ontario")
    page.focus("#morebtn")
    page.evaluate(
        "document.getElementById('morebtn').click(); document.getElementById('q').focus();"
    )
    cards(page, 390)
    assert page.evaluate(f"{ACTIVE}.id") == "q"


def test_show_more_that_fails_gives_the_keyboard_its_button_back(open_page):
    page = open_page("search.html#q=a+bird&prov=Ontario", fail=2)
    page.focus("#morebtn")
    page.keyboard.press("Enter")
    page.wait_for_function("document.getElementById('status').textContent.includes('went wrong')")
    assert page.evaluate(f"{ACTIVE}.id") == "morebtn" and page.locator("#morebtn").is_enabled()
    assert page.evaluate("location.hash") == "#q=a+bird&prov=Ontario"


def test_a_filter_change_while_a_search_is_on_its_way_does_not_stop_it(open_page):
    link = "search.html#q=a+frog&drop=47170:Fungi"
    want = card_ids(open_page(link))
    page = open_page("search.html#q=a+bird")
    assert card_ids(page) != want
    page.fill("#q", "a frog")
    page.press("#q", "Enter")
    page.wait_for_function("location.hash === '#q=a+frog'")
    page.wait_for_timeout(300)  # the frog search is encoding
    page.evaluate("location.hash = '#q=a+frog&drop=47170:Fungi'")
    page.wait_for_timeout(2500)
    assert card_ids(page) == want
    assert page.locator("#rh").inner_text() == f'Photos matching "a frog" ({len(want)})'
    assert page.errors == []


@pytest.mark.parametrize("lang", ["", "?lang=fr"])
def test_photos_already_under_the_searched_name_are_left_out_in_one_press(open_page, lang):
    """Two in five hits carry one species, half of those as its subspecies: one button leaves them
    out, lays out the next 200, and is taken back from the filter's chip."""
    page = open_page(f"search.html{lang}#q=a+bird")

    def observations(route):
        ids = [int(i) for i in parse_qs(urlparse(route.request.url).query)["id"][0].split(",")]
        rows = []
        for i in ids:
            t = {"id": 9, "name": "Acer", "rank": "genus", "ancestor_ids": [1, 9]}
            if i % 5 == 0:
                t = {"id": 77, "name": "Acer rubrum", "rank": "species"}
                t["ancestor_ids"] = [1, 9, 77]
            if i % 5 == 1:
                t = {"id": 78, "name": "Acer rubrum rubrum", "rank": "variety"}
                t["ancestor_ids"] = [1, 9, 77, 78]
            rows.append({"id": i, "quality_grade": "needs_id", "photos": [], "taxon": t})
        route.fulfill(json={"results": rows}, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/observations*", observations)
    page.reload()
    page.wait_for_selector("#unnamed")
    first = card_ids(page)
    named = [i for i in first if i % 5 < 2]
    words = (
        "Retirer les {} déjà nommées Acer rubrum"
        if lang
        else "Leave out the {} already named Acer rubrum"
    )
    assert page.locator("#unnamed").inner_text() == words.format(len(named))
    page.click("#unnamed")
    page.wait_for_function(f"document.querySelectorAll('.card').length > {len(first)}")
    left = card_ids(page)
    assert not [i for i in left if i % 5 < 2]
    assert left[: len(first) - len(named)] == [i for i in first if i % 5 > 1]
    assert page.evaluate("location.hash") == "#q=a+bird&drop=77:Acer+rubrum&depth=400"
    assert page.locator("#unnamed").count() == 0 and page.evaluate(f"{ACTIVE}.id") == "rh"
    page.locator("#chips button").click()
    page.wait_for_selector("#unnamed")
    assert len(card_ids(page)) == 400
    page.evaluate("location.hash = '#q=a+bird&keep=77:Acer+rubrum'")
    page.wait_for_function("!document.querySelector('#unnamed')")
    assert card_ids(page) == named  # a species the reader keeps is not offered to leave out
    assert page.errors == []
