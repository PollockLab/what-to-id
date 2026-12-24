"""The places and the rarity file wait for a reader: a filter on the default tab reads neither,
and what needs one asks for it and ends on what a page that had it from the start shows.
iNaturalist is stubbed."""

import json

import numpy as np
import pytest

from what_to_id import page_identify, pool_levels

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_fit_browser as fb
from . import test_identify_gaps_browser as gb

browser = eb.browser
pw = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """Ranges, the fit bits and the survey days in the rows: nothing reads a place at the start."""
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("identify-lazy")
    ids = np.random.default_rng(1).choice(2**32 - 2, ib.N, replace=False) + 1
    score = np.random.default_rng(2).normal(size=ib.N).astype("float32")
    server, pts = ib.serve(root, ib.pool_frame(ids), score, ranges=fb.write_ranges)
    pool_levels.build(
        root, parquet=root / "identify.parquet", ranges=root / "ranges", get=gb.checklist
    )
    page_identify.build(root)
    yield f"http://127.0.0.1:{server.server_port}", pts, root
    server.shutdown()


WEST = [-124, 48, -123.3, 48, -123.3, 50, -124, 50]
SHOWN = (
    "({view: __identify.view(), total: __identify.total(), count: count.innerText,"
    " tabs: tabs.innerText, cards: [...document.querySelectorAll('#grid .card')].slice(0, 8)"
    ".map(c => c.dataset.id + ' ' + c.innerText)})"
)


def opened(browser, base, hash_):
    page = ib.open_identify(browser, base, hash_)
    fb.settled(page)
    assert "checklist.json" not in asked(page)
    return page


def asked(page):
    """The names of every file the page has requested."""
    return page.evaluate(
        "performance.getEntriesByType('resource').map(e => e.name.split('/').pop())"
    )


def shown(page):
    return json.loads(page.evaluate(f"JSON.stringify({SHOWN})"))


def reads(page, name):
    page.wait_for_function(
        "n => performance.getEntriesByType('resource').some(e => e.name.endsWith(n))", arg=name
    )


def to(page, hash_):
    page.evaluate("h => location.hash = h", hash_)
    page.wait_for_timeout(300)  # the address is read on a timer
    page.wait_for_load_state("networkidle")


def same(page, browser, base, hash_):
    """The page shows what a page opened on this address shows."""
    want = ib.open_identify(browser, base, hash_)
    fb.settled(want)
    try:
        page.wait_for_function(
            f"w => JSON.stringify({SHOWN}) === w", arg=want.evaluate(f"JSON.stringify({SHOWN})")
        )
    except pw.TimeoutError:
        assert shown(page) == shown(want)
    assert page.errors == [] and want.errors == []
    want.close()


def test_a_month_on_the_default_tab_reads_neither_the_places_nor_the_rarity(browser, site):
    base, _, _ = site
    f = fb.files(base)
    page = opened(browser, base, "#lvl=1")
    before = page.evaluate("__identify.total()[1]")
    to(page, "#lvl=1&months=8")
    assert 0 < page.evaluate("__identify.total()[1]") < before
    assert f["places"] not in asked(page) and f["rare"] not in asked(page)
    same(page, browser, base, "#lvl=1&months=8")


def test_an_area_reads_the_places(browser, site):
    base, _, _ = site
    page = opened(browser, base, "#lvl=1")
    hash_ = "#lvl=1&area=" + page.evaluate("r => MapArea.encode([r])", WEST)
    to(page, hash_)
    reads(page, fb.files(base)["places"])
    same(page, browser, base, hash_)


def test_level_3_reads_the_places_and_counts_as_its_own_address_does(browser, site):
    base, _, _ = site
    f = fb.files(base)
    page = opened(browser, base, "#lvl=1")
    assert f["places"] not in asked(page)
    ib.tab(page, 3).click()
    reads(page, f["places"])
    same(page, browser, base, "#lvl=3")


def test_a_rarity_weight_reads_the_rarity_file_and_orders_as_its_address_does(browser, site):
    base, _, _ = site
    f = fb.files(base)
    page = opened(browser, base, "#lvl=1&pri=none")
    page.click("#sortb")
    assert page.is_visible("#pw-rare") and f["rare"] not in asked(page)
    gb.slide(page, "#pw-rare", 100)
    reads(page, f["rare"])
    same(page, browser, base, "#lvl=1&pri=rare:100")


RARE = "document.getElementById('pw-rare')"


def held(page, base):
    """The rarity file kept on its way: the routes to let through or cut."""
    got = []
    page.route("**/" + fb.files(base)["rare"], lambda r: got.append(r))
    page.click("#sortb")
    with page.expect_request("**/" + fb.files(base)["rare"]):  # asked a moment after the cue
        gb.slide(page, "#pw-rare", 100)
    page.wait_for_function("psum.innerText.includes('(reading the rarity file…)')")
    assert page.is_visible("#psum")
    return got


def test_a_rarity_weight_says_it_is_reading_until_the_file_lands(browser, site):
    base, _, _ = site
    page = opened(browser, base, "#lvl=1&pri=none")
    got = held(page, base)
    assert "rare:100" in page.evaluate("location.hash")
    got[0].continue_()
    same(page, browser, base, "#lvl=1&pri=rare:100")
    assert "rarity file" not in page.inner_text("#psum")


@pytest.mark.parametrize("start", ["#lvl=1", "#lvl=1&pri=none"])
def test_a_rarity_file_that_fails_says_so_and_drops_the_weight(browser, site, start):
    base, _, _ = site
    page = opened(browser, base, start)
    got = held(page, base)
    page.focus("#pw-rare")
    page.route("**/" + fb.files(base)["rare"], lambda r: r.abort())  # and any second try
    got[0].abort()
    page.wait_for_function("psum.innerText.includes('The rarity file did not load')")
    assert page.is_visible("#psum")
    assert "rare" not in page.evaluate("location.hash")
    assert "arest" not in page.inner_text("#psum") and "rarity file…" not in page.inner_text(
        "#psum"
    )
    assert page.evaluate(f"{RARE}.value") == "0" and page.is_visible("#pw-rare")
    assert page.evaluate(f"document.activeElement === {RARE}")
    gb.slide(page, "#pw-rare", 60)  # a second try is answered the same way, at once
    page.wait_for_function(f"{RARE}.value === '0' && !location.hash.includes('rare')")
    same(page, browser, base, start)
    fr = browser.new_page(viewport={"width": 1000, "height": 900})
    fr.route("**/" + fb.files(base)["rare"], lambda r: r.abort())
    fr.route("**/*inaturalist*", lambda r: r.abort())
    fr.goto(f"{base}/identify.html?lang=fr#lvl=1&pri=rare:100")
    fr.wait_for_function("window.__identify && !location.hash.includes('rare')")
    fr.click("#sortb")
    assert fr.is_visible("#psum")
    assert "Le fichier de rareté n'a pas pu être chargé" in fr.inner_text("#psum")
