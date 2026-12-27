"""The national Identify page's Where lists the provinces and territories the pool names."""

import re
from urllib.parse import quote

import numpy as np
import pytest

from what_to_id import page_identify, split_page

from . import test_embeddings_browser as eb
from . import test_explore_home_browser as eh
from . import test_identify_browser as ib
from . import test_identify_first_browser as fb
from .embeddings_fixture import pool_frame

browser = eb.browser
NAMES = np.repeat(["Quebec", "Manitoba", "British Columbia", None], [10, 10, 30, 10])


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    pytest.importorskip("pyarrow")
    frame = pool_frame(np.arange(1000, 1060))
    frame["admin1"] = NAMES
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        score = np.zeros(len(frame), dtype="float32")
        root = tmp_path_factory.mktemp("province-site")
        server, _ = ib.serve(root, frame, score)
        split_page.build(root, data_url=None)  # Explore, with Identify as a pane
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _where(page):
    """Opens Where with its live map left empty: the map's libraries come from the CDN."""
    page.route(
        "**/map.html*",
        lambda r: r.fulfill(body="") if r.request.resource_type == "document" else r.continue_(),
    )
    page.click("#bwhere")


def _ids(page):
    page.wait_for_function(eb.POOL + " && __identify.total()[6] > 0")
    return sorted(page.evaluate("__identify.view()[6]"))


def test_a_province_filters_the_cards_and_stays_in_the_address(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all")
    assert _ids(page) == list(range(1000, 1060))
    _where(page)
    options = page.locator("#prov option").all_inner_texts()
    assert options == ["All of Canada", "British Columbia", "Manitoba", "Quebec", "Unknown"]
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert _ids(page) == list(range(1000, 1010))
    assert "prov=Quebec" in page.evaluate("location.hash")
    assert page.inner_text("#bwhere b") == "Quebec"

    page.reload()  # the address restores the province
    assert _ids(page) == list(range(1000, 1010))
    assert page.input_value("#prov") == "2" and page.inner_text("#bwhere b") == "Quebec"

    _where(page)
    page.select_option("#prov", label="British Columbia")
    page.wait_for_function("__identify.view()[6].length === 30")
    assert "prov=British%20Columbia" in page.evaluate("location.hash")
    page.select_option("#prov", label="Unknown")  # the records with no province are not dropped
    page.wait_for_function("__identify.view()[6].length === 10")
    assert _ids(page) == list(range(1050, 1060))
    page.select_option("#prov", label="All of Canada")
    page.wait_for_function("__identify.view()[6].length === 60")
    assert "prov=" not in page.evaluate("location.hash")
    assert page.inner_text("#bwhere b") == "Anywhere" and page.errors == []


def test_the_maps_province_beside_it_filters_the_cards_and_clears(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all")
    assert len(_ids(page)) == 60
    send = "n => postMessage({type: 'wtid-prov', prov: n}, location.origin)"
    for name, n in (("Quebec", 10), ("Atlantis", 60), ("British Columbia", 30), ("", 60)):
        page.evaluate(send, name)
        page.wait_for_function(f"__identify.view()[6].length === {n}")
    assert page.errors == []


def test_on_a_phone_explores_identify_pane_applies_the_addresss_province(browser, national):
    # a phone keeps no map frame to send the province, so the pane reads it from its own address
    page = eh.open_page(browser, f"{national}/explore.html#lvl=all&prov=Quebec", width=390)
    page.route(ib.WTB, lambda r: r.abort())
    assert page.evaluate("[...document.querySelectorAll('iframe')].map(f => f.id)") == ["identify"]
    pane = page.query_selector("#identify").content_frame()
    pane.wait_for_function("window.__identify?.total()[6] === 10")
    page.wait_for_function("document.getElementById('site-held')?.hidden")  # Where is applied
    assert "prov=Quebec" in page.evaluate("location.hash") and page.errors == []
    page.close()
    # at 1280 px the map's frame sends it, and clears it, so the pane's own address holds none
    page = eh.open_page(browser, f"{national}/explore.html#lvl=all&prov=Quebec")
    assert "prov=" not in page.evaluate("document.getElementById('identify').src")
    assert "prov=Quebec" in page.evaluate("document.getElementById('map').src")
    page.close()


def test_on_a_phone_a_province_cleared_before_the_records_land_stays_cleared(browser, national):
    page = eh.open_page(browser, "about:blank", width=390)
    page.route(ib.WTB, lambda r: r.abort())
    held = []  # the pane's records wait; the Filters sheet's map reads its own
    page.route(
        eb.POOL_FILE,
        lambda r: held.append(r) if "identify" in r.request.frame.url else r.continue_(),
    )
    page.goto(f"{national}/explore.html#lvl=all&prov=Quebec")
    page.click("#sbf")
    page.locator("#sbc li", has_text="Quebec").locator("button").click()
    page.wait_for_function("!location.hash.includes('prov=')")
    pane = page.query_selector("#identify").content_frame()
    assert held and pane.evaluate("!window.__identify")
    page.unroute(eb.POOL_FILE)
    for r in held:
        r.continue_()
    pane.wait_for_function("window.__identify?.total()[6] > 0")
    pane.wait_for_function("__identify.total()[6] === 60")  # the pane's own address still names it
    assert page.errors == []
    page.close()


def test_the_quick_picks_count_no_group_while_a_province_is_set(browser, national):
    # the groups' counts are of every record in Canada, more than the province's whole list
    page = ib.open_identify(browser, national, "#lvl=all")
    page.click("#bwhat")
    rows = page.locator("#sgwhat .sgr[data-k^='g:']")
    assert all("to identify" in t for t in rows.all_inner_texts()) and rows.count()
    names = rows.locator(".sgt2").all_inner_texts()
    assert names
    page.keyboard.press("Escape")
    _where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    page.click("#bwhat")
    page.wait_for_function("!document.querySelector('#sgwhat .sgr').textContent.includes('to id')")
    assert rows.locator(".sgt2").all_inner_texts() == names  # the same groups, in the same order
    assert not [t for t in rows.all_inner_texts() if "to identify" in t] and page.errors == []


def test_clear_filters_drops_the_province(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all&prov=Manitoba")
    assert _ids(page) == list(range(1010, 1020))
    page.click("#fclear")
    page.wait_for_function("__identify.view()[6].length === 60")
    assert page.input_value("#prov") == "-1" and page.errors == []


def test_french_names_the_provinces(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all&prov=British%20Columbia")
    assert len(_ids(page)) == 30
    with page.expect_event("load"):
        page.click('.lng a[lang="fr"]')
    assert len(_ids(page)) == 30 and page.evaluate("document.documentElement.lang") == "fr"
    _where(page)
    assert page.locator("#prov option").all_inner_texts() == [
        "Tout le Canada",
        "Colombie-Britannique",
        "Manitoba",
        "Québec",
        "Inconnu",
    ]
    assert page.inner_text('label[for="prov"]') == "Province ou territoire"
    assert page.inner_text("#bwhere b") == "Colombie-Britannique"
    assert "prov=British%20Columbia" in page.evaluate("location.hash")  # the address stays English
    assert page.errors == []


def test_a_pool_without_provinces_shows_no_list(browser, tmp_path):
    frame = pool_frame(np.arange(1000, 1020))
    server, _ = ib.serve(tmp_path, frame, np.zeros(len(frame), dtype="float32"))
    try:
        page = ib.open_identify(browser, f"http://127.0.0.1:{server.server_port}", "#prov=Quebec")
        page.wait_for_function("__identify.total().some(Boolean)")
        _where(page)
        assert page.locator("#prow").is_hidden() and page.errors == []
        assert page.evaluate("__identify.ids().length") > 0  # an unknown prov= filters nothing
    finally:
        server.shutdown()


# the province file is read when a province is picked (or in the address), not on every load
SEEN = """
window.__cards = new Set();
const note = n => n.querySelectorAll && [n, ...n.querySelectorAll('.card')].forEach(
  c => c.dataset && c.dataset.id && __cards.add(+c.dataset.id));
new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(note)))
  .observe(document, {childList: true, subtree: true});
"""


class _Spy:
    """A browser whose pages record the pool-admin1 requests and every card id drawn."""

    def __init__(self, browser):
        self.browser = browser

    def new_page(self, **kw):
        page = self.browser.new_page(**kw)
        page.asked = []
        page.on("request", lambda r: page.asked.append(r.url) if "pool-admin1" in r.url else None)
        page.add_init_script(SEEN)
        return page


def test_a_default_load_does_not_read_the_province_file(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1060))
    assert asked == [] and page.errors == []


def test_a_province_in_the_address_waits_for_the_file_and_never_draws_another(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all&prov=Quebec")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1010))
    assert len(asked) == 1, asked
    assert set(page.evaluate("[...__cards]")) <= set(range(1000, 1010))
    assert page.errors == []


def test_a_province_picked_later_reads_the_file_once_and_clearing_does_not_again(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1060))
    assert asked == []
    _where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert _ids(page) == list(range(1000, 1010)) and len(asked) == 1
    assert page.evaluate("__identify.view()[6]") == ib.open_identify(
        browser, national, "#lvl=all&prov=Quebec"
    ).evaluate("__identify.view()[6]")  # the order of a cold load with the province in the address
    page.select_option("#prov", label="All of Canada")
    page.wait_for_function("__identify.view()[6].length === 60")
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert len(asked) == 1 and page.errors == []


def test_a_failed_province_file_leaves_the_default_list(browser, national):
    page = ib.open_identify(browser, national, "#lvl=all")
    page.route("**/pool-admin1*", lambda r: r.abort())
    assert _ids(page) == list(range(1000, 1060))
    _where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("document.getElementById('prov').value === '-1'")
    page.wait_for_function("__identify.view()[6].length === 60")
    assert "prov=" not in page.evaluate("location.hash") and page.errors == []


def test_another_filter_while_the_province_file_is_held_never_draws_another_province(
    browser, national
):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked, held = page.asked, []
    assert _ids(page) == list(range(1000, 1060))
    page.route("**/pool-admin1*", lambda r: held.append(r))  # the file is slow, not failed
    page.evaluate("__cards.clear()")
    _where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("document.getElementById('grid').getAttribute('aria-busy') === 'true'")
    page.evaluate("document.querySelectorAll('#cats .cat')[1].click()")  # a group: put() refreshes
    group = page.evaluate("location.hash").split("groups=")[1].split("&")[0]
    assert page.evaluate("document.getElementById('grid').getAttribute('aria-busy')") == "true"
    assert not set(page.evaluate("[...__cards]")) & set(range(1010, 1060))
    for _ in range(50):  # the route handler runs after the page has gone busy
        if held:
            break
        page.wait_for_timeout(100)
    assert len(held) == 1 and len(asked) == 1
    held[0].continue_()
    page.wait_for_function("__identify.view()[6].length > 0 && __identify.view()[6].length < 10")
    cold = ib.open_identify(browser, national, f"#lvl=all&groups={group}&prov=Quebec")
    assert _ids(cold) and _ids(page) == _ids(cold)
    assert page.evaluate("__identify.view()[6]") == cold.evaluate("__identify.view()[6]")
    assert not set(page.evaluate("[...__cards]")) & set(range(1010, 1060))
    assert len(asked) == 1 and page.errors == []


def test_a_province_arriving_by_the_address_after_load_and_back(browser, national):
    page = ib.open_identify(_Spy(browser), national, "#lvl=all")
    asked = page.asked
    assert _ids(page) == list(range(1000, 1060))
    default = page.evaluate("__identify.view()[6]")
    page.evaluate("location.hash = '#lvl=all&prov=Quebec'")
    page.wait_for_function("__identify.view()[6].length === 10")
    assert page.evaluate("__identify.view()[6]") == ib.open_identify(
        browser, national, "#lvl=all&prov=Quebec"
    ).evaluate("__identify.view()[6]")
    assert len(asked) == 1 and page.input_value("#prov") == "2"
    page.go_back()
    page.wait_for_function("__identify.view()[6].length === 60")
    assert page.evaluate("__identify.view()[6]") == default
    assert page.input_value("#prov") == "-1" and len(asked) == 1 and page.errors == []


N = 2100
PLACES = ["Ontario", "Quebec", "Ontario", None, "Prince Edward Island"]


def national_site(root, ranges=None):
    """A national site whose records have levels and scores: `ib.site`'s, each with a province."""
    pytest.importorskip("pyarrow")
    frame = pool_frame(np.random.default_rng(1).choice(2**32 - 2, N, replace=False) + 1)
    frame["admin1"] = np.resize(np.array(PLACES, dtype=object), N)
    # more taxa than a first list holds, and a small province of one-record taxa: its file's own
    i = np.arange(N)
    frame.loc[i % 50 == 3, "admin1"] = "Yukon"
    frame["taxon_id"] = np.where(i % 50 == 3, 3000 + i, 2000 + i % 100)
    frame["taxon_name"] = "Taxon " + frame["taxon_id"].astype(str)
    tree = {int(t): [900, f"Taxon {t}", "", "species"] for t in frame["taxon_id"].unique()}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        mp.setattr(ib, "TREE", ib.TREE | tree)
        score = np.random.default_rng(2).normal(size=N).astype("float32")
        return ib.serve(root, frame, score, ranges=ranges)[0]


@pytest.fixture(scope="module")
def levelled(tmp_path_factory):
    server = national_site(tmp_path_factory.mktemp("province-first"))
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def _first(base, name):
    """A province's first lists, from the file the map lists for its address."""
    return fb.first_file(base, "first_prov=" + quote(name))["s"]["prov=" + quote(name)]


@pytest.mark.parametrize("name", ["Ontario", "Prince Edward Island"])
def test_a_province_first_list_is_the_list_the_page_builds(browser, levelled, name):
    want = _first(levelled, name)
    # as test_the_first_lists_are_the_lists_the_page_builds: every level in its default order
    page = ib.open_identify(browser, levelled, f"#prov={quote(name)}&mix=off&lvl=3")
    page.wait_for_load_state("networkidle")  # level 3's cap reads the look-alikes
    view, total = page.evaluate("__identify.view()"), page.evaluate("__identify.total()")
    kinds = [k for k, _ in page_identify.KINDS]
    for lv in (1, 3):
        # a cut list, not an empty one (level 3's Best 5% is too few here for the cut)
        assert want["rows"][lv] and (lv == 3 or want["n"][lv] < want["total"][lv])
        assert total[lv] == want["total"][lv]
        assert [r[0] for r in want["rows"][lv]] == view[lv][:200] and want["n"][lv] == len(view[lv])
    assert total[5] == sum(want["total"][k] for k in kinds)
    assert view[5] == [r[0] for k in kinds for r in want["rows"][k]]
    assert want["total"][6] == PLACES.count(name) * N // len(PLACES) and len(want["rows"]) == 6
    assert page.errors == []


def test_a_province_in_the_address_shows_its_first_cards_before_the_records(browser, levelled):
    want = [r[0] for r in _first(levelled, "Ontario")["rows"][1][:12]]
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors, asked, held = [], [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: asked.append(r.url.rsplit("/", 1)[-1]))
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.route(ROWS, lambda r: held.append(r))
    page.goto(f"{levelled}/identify.html#prov=Ontario&lvl=1&mix=off")  # no visitor's own order
    page.wait_for_selector("#grid .card .ph img")
    assert fb.cards(page) and [c[0] for c in fb.cards(page)] == want
    assert (
        page.inner_text("#tabs [data-lv='6'] b") == "840"
    )  # the province's records, not the pool's
    assert page.evaluate("window.__identify") is None
    best = page.inner_text("#tabs [data-lv='3']")  # the province's Best 5%, as the records count it
    assert not [u for u in asked if "first-more" in u]  # its own file, in the groups' place
    for other in ("months=9", "risk=1", "groups=Aves"):  # a second filter: no list is built for it
        page.evaluate(f"location.hash = 'prov=Ontario&lvl=1&mix=off&{other}'")
        page.wait_for_function("!document.querySelector('#grid .card')")
    page.evaluate("location.hash = 'prov=Ontario&lvl=1&mix=off'")
    page.wait_for_selector("#grid .card .ph img")
    eb.land(page, held)
    page.wait_for_selector("#grid .card .ph img")
    assert [c[0] for c in fb.cards(page)][:12] == want == page.evaluate("__identify.view()[1]")[:12]
    assert page.inner_text("#tabs [data-lv='6'] b") == "840"  # the count stays with the records in
    page.wait_for_load_state("networkidle")
    n = page.evaluate("__identify.total()[3]")
    assert 0 < n < 100 and best.split()[-1] == str(n)  # a phone's tab leaves the cut's name out
    assert page.inner_text("#tabs [data-lv='3']") == best
    assert page.errors == []


def test_a_province_files_own_taxa_name_its_cards_as_the_records_do(browser, levelled):
    own = len(fb.first_file(levelled, "first")["taxa"])  # the province file's indices count on
    rows = _first(levelled, "Yukon")["rows"][2][:12]  # Close calls: its level 1 is all in Canada's
    assert any(own <= r[1] < 0xFFFF for r in rows) and any(r[1] < own for r in rows)
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors, held = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{levelled}/identify.html#prov=Yukon&lvl=5&kind=2&mix=off")
    page.wait_for_selector("#grid .card .ph img")
    early = [c[:2] for c in fb.cards(page)]
    assert [c[0] for c in early] == [r[0] for r in rows] and page.evaluate(
        "window.__identify"
    ) is None
    eb.land(page, held)
    page.wait_for_selector("#grid .card .ph img")
    assert [c[:2] for c in fb.cards(page)][: len(early)] == early and page.errors == []


def test_an_address_without_a_province_or_a_site_without_the_file_reads_none(browser, levelled):
    for hash_, block in (("#lvl=1", None), ("#prov=Ontario&lvl=1", "**/pool-levels-first-prov*")):
        page = browser.new_page(viewport={"width": 380, "height": 800})
        asked = []
        page.on("request", lambda r, a=asked: a.append(r.url.rsplit("/", 1)[-1]))
        eb.stub_inat(page, None)
        page.route(ib.WTB, lambda r: r.abort())
        if block:  # the file fails: the province's cards wait for the records, as without it
            page.route(block, lambda r: r.abort())
        page.goto(f"{levelled}/identify.html{hash_}")
        page.wait_for_function(eb.POOL)
        page.wait_for_selector("#grid .card")
        assert bool(block) == any("first-prov" in u for u in asked)
        page.close()


ROWS = re.compile(r"/pool-(\d+|rows(-prov(?:-[a-z0-9-]+)?)?)\.\w+\.bin")  # the province's rows too
SHOWN = (
    "JSON.stringify([[...document.querySelectorAll('#grid .card')].slice(0, 12)"
    ".map(c => c.dataset.id + ' ' + c.innerText), tabs.innerText,"
    " document.querySelector('#bwhere b').textContent, document.querySelector('#sortb').innerText])"
)


def test_a_province_the_map_does_not_name_leaves_the_address_and_canada_shows(browser, levelled):
    seen = []
    for hash_ in ("#lvl=1", "#prov=Nowhere&lvl=1"):
        page = browser.new_page(viewport={"width": 1000, "height": 900})
        eb.stub_inat(page, None)
        page.route(ib.WTB, lambda r: r.abort())
        page.route(ROWS, lambda r: None)  # held: the first list answers, as for Canada
        page.goto(f"{levelled}/identify.html{hash_}")
        page.wait_for_selector("#grid .card")
        assert page.evaluate("location.hash") == "#lvl=1"
        seen.append(page.evaluate(f"JSON.parse({SHOWN}).slice(1)"))  # the tabs, Where and the order
        page.close()
    assert seen[0] == seen[1] and seen[0][1] == "Anywhere"


@pytest.mark.parametrize(
    "lang, name, where", [("", "Ontario", "Ontario"), ("?lang=fr", "Quebec", "Québec")]
)
def test_a_lone_province_reads_no_records_until_a_filter_is_pressed(
    browser, levelled, lang, name, where
):
    hash_ = f"#prov={name}&lvl=1&mix=7"  # one visitor's order on both pages
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors, asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: asked.append(r.url) if ROWS.search(r.url) else None)
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.goto(f"{levelled}/identify.html{lang}{hash_}")
    page.wait_for_selector("#grid .card .ph img")
    page.wait_for_timeout(2500)  # past the bulk files' wait for the first paint
    assert page.evaluate("window.__identify") is None and asked == []
    assert page.inner_text("#bwhere b") == where
    assert page.inner_text("#tabs [data-lv='6'] b") == str(PLACES.count(name) * N // len(PLACES))
    early = page.evaluate(SHOWN)
    page.click("#bwhat")  # a filter: the records are asked for
    page.wait_for_function("window.__identify")
    assert asked
    page.keyboard.press("Escape")
    want = ib.open_identify(browser, levelled, lang + hash_)  # asks for the records at once
    for p in (page, want):
        p.wait_for_load_state("networkidle")
        p.wait_for_selector("#grid .card .ph img")
    assert page.evaluate(SHOWN) == want.evaluate(SHOWN) == early
    assert page.errors == [] and want.errors == []
