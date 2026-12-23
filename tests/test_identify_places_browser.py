"""The Identify page before pool-places.bin is in: the lists stand without the coordinates, an area
waits for them, and what the page shows of a place follows when they land."""

import numpy as np
import pytest

from what_to_id import page_identify, pool_levels

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_gaps_browser as gb
from . import test_identify_ranges_browser as rb
from .test_identify_loading_browser import OPACITY

browser = eb.browser
site = ib.site
ranges = rb.site
PLACES = "**/pool-places*"
WEST = [-124, 48, -123, 48, -123, 50, -124, 50]  # half the records
VIEW = "[1, 2, 3, 4, 5].map(k => __identify.view()[k] || [])"


@pytest.fixture(scope="module")
def gapped(tmp_path_factory):
    """A site whose rows file holds the survey days."""
    pytest.importorskip("pyarrow")
    root = tmp_path_factory.mktemp("identify-gapped")
    ids = np.random.default_rng(1).choice(2**32 - 2, ib.N, replace=False) + 1
    score = np.random.default_rng(2).normal(size=ib.N).astype("float32")
    server, _ = ib.serve(root, ib.pool_frame(ids), score)
    pool_levels.build(root, parquet=root / "identify.parquet", get=gb.checklist)
    page_identify.build(root)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def opened(browser, base, hash_, held=None):
    """The page with its records in; `held` catches the requests for the places."""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.errors, page.asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: page.asked.append(r.url))
    eb.stub_inat(page, None)
    gb.stub_checklist(page)
    if held is not None:
        page.route(PLACES, lambda r: held.append(r))
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_function(eb.POOL + " && __identify.looked()")
    return page


def wait_for(page, held):
    for _ in range(100):
        if held:
            return
        page.wait_for_timeout(50)
    raise AssertionError("the places were not asked for")


@pytest.mark.parametrize("hash_", ["#lvl=1&mix=off", "#lvl=3&mix=off", "#lvl=1&gap=0-10"])
def test_days_in_the_rows_give_the_checklists_lists_before_the_places(browser, site, gapped, hash_):
    want = opened(browser, site[0], hash_)
    want.wait_for_load_state("networkidle")
    gb.settle(want)
    held = []
    page = opened(browser, gapped, hash_, held)
    page.wait_for_selector("#grid .card")
    assert page.evaluate(VIEW) == want.evaluate(VIEW)
    assert any(u.startswith(gb.DIR) for u in want.asked)
    assert not any(u.startswith(gb.DIR) for u in page.asked)
    wait_for(page, held)
    if "lvl=3" not in hash_:  # only Narrow it down shows the badge
        return
    link = page.locator("#grid .card a.gapx").first
    assert "at=" not in link.get_attribute("href") and "?res=25000" in link.get_attribute("href")
    held[0].continue_()
    page.wait_for_function("/[?]at=4/.test(document.querySelector('#grid a.gapx').href)")
    assert page.evaluate(VIEW) == want.evaluate(VIEW)
    assert page.errors == [] and want.errors == []


def test_an_area_dims_the_cards_until_the_places_are_in(browser, gapped):
    held = []
    page = opened(browser, gapped, "#lvl=1", held)
    page.wait_for_selector("#grid .card")
    before = page.evaluate("__identify.total()[1]")
    area = page.evaluate("r => MapArea.encode([r])", WEST)
    page.evaluate("h => location.hash = h", f"#lvl=1&area={area}")
    page.wait_for_function("document.getElementById('grid').getAttribute('aria-busy') === 'true'")
    assert all(o < 1 for o in page.eval_on_selector_all("#grid .card", f"l => l.map({OPACITY})"))
    assert "Reading the places" in page.inner_text("#count")
    wait_for(page, held)
    page.unroute(PLACES)
    page.route(PLACES, lambda r: r.abort())
    held[0].abort()
    page.wait_for_function("/Could not load/.test(document.querySelector('#status').textContent)")
    assert page.get_attribute("#grid", "aria-busy") is None
    page.unroute(PLACES)
    page.click("#retry")
    page.wait_for_function("n => __identify.total()[1] !== n", arg=before)
    assert page.get_attribute("#grid", "aria-busy") is None
    link = opened(browser, gapped, f"#lvl=1&area={area}")  # the same area in the first address
    assert link.evaluate("__identify.view()[1]") == page.evaluate("__identify.view()[1]")
    assert 0 < link.evaluate("__identify.total()[1]") < before
    assert page.errors == [] and link.errors == []


def test_a_choice_made_while_an_area_waits_leaves_the_cards_dimmed(browser, gapped):
    held = []
    page = opened(browser, gapped, "#lvl=1", held)
    page.wait_for_selector("#grid .card")
    before = page.evaluate("__identify.total()[1]")
    area = page.evaluate("r => MapArea.encode([r])", WEST)
    page.evaluate("h => location.hash = h", f"#lvl=1&area={area}")
    page.wait_for_function("document.getElementById('grid').getAttribute('aria-busy') === 'true'")
    page.evaluate("document.querySelector('[data-preset=newest]').click()")
    page.wait_for_function("location.hash.includes('pri=none')")
    page.wait_for_timeout(300)  # the sort redraws on a timer
    assert page.get_attribute("#grid", "aria-busy") == "true"
    assert page.evaluate("__identify.total()[1]") == before
    assert "Reading the places" in page.inner_text("#count")
    wait_for(page, held)
    held[0].continue_()
    page.wait_for_function("n => __identify.total()[1] !== n", arg=before)
    assert 0 < page.evaluate("__identify.total()[1]") < before
    assert page.get_attribute("#grid", "aria-busy") is None and page.errors == []


def test_an_open_range_map_gets_its_point_when_the_places_land(browser, ranges):
    held = []
    page = opened(browser, ranges, "#lvl=5&kind=2", held)
    chip = page.locator(".rchip", has_text="Fits the look-alike")
    chip.wait_for(state="attached")
    ib.panel(page, page.locator(".card", has=chip))
    chip.click()
    canvas = page.locator("#rpop canvas")
    page.route(gb.DIR + "**", lambda r: None)  # the checklist's own redraw closes the popover
    assert canvas.get_attribute("aria-label").startswith("Range map of Taxon 4 and Bombus a")
    wait_for(page, held)
    held[0].continue_()
    page.wait_for_function(
        "/this record is outside the range of Taxon 4, inside the range of Bombus a/"
        ".test(document.querySelector('#rpop canvas').getAttribute('aria-label'))"
    )
    assert page.locator("#rpop").is_visible() and page.errors == []
