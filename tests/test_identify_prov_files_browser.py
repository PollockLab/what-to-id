"""A national Identify address that names a province reads that province's files (`pool_prov`),
and shows what the whole pool shows for it. iNaturalist is stubbed."""

import json
import re
from urllib.parse import quote
from urllib.request import urlopen

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_fit_browser as ft
from . import test_identify_province_browser as pb

browser = eb.browser
levelled = pb.levelled


def _pressed(browser, base, hash_):
    """A page at a lone province's address after a filter press, and every pool file it asks."""
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors, page.asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: page.asked.append(r.url.rsplit("/", 1)[1]))
    page.route(re.compile(r"https://[\w.-]*inaturalist\.org/.*"), lambda r: r.abort())
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.goto(f"{base}/identify.html{hash_}")
    _press(page)
    return page


def _press(page):
    page.wait_for_selector("#grid .card .ph img")
    page.click("#bwhat")
    page.wait_for_function("window.__identify")
    page.keyboard.press("Escape")


def _tabs(page, where):
    """What each level's tab shows, the province in Where, on a second visit: the files a tab
    reads late (the margins) are in by then."""
    out = []
    shown = page.eval_on_selector_all("#tabs [data-lv]", "t => t.map(x => x.dataset.lv)")
    assert {"1", "3"} <= set(shown)
    levels = sorted(set(shown) & set("12345"))
    for lv in 2 * levels:
        page.click(f"#tabs [data-lv='{lv}']")
        page.wait_for_load_state("networkidle")
        page.wait_for_function(f"document.querySelector('#bwhere b').textContent === '{where}'")
        page.wait_for_function(
            "[...document.querySelectorAll('#grid .card')].slice(0, 12)"
            ".every(c => c.querySelector('.ph img'))"
        )
        out.append(page.evaluate(pb.SHOWN) + page.evaluate("JSON.stringify(__identify.view())"))
    return out[len(levels) :]


@pytest.mark.parametrize("name", ["Ontario", "Prince Edward Island"])
def test_a_province_reads_its_own_files_and_shows_what_the_pool_shows(browser, levelled, name):
    files = json.loads(urlopen(f"{levelled}/map-meta.json").read())["files"]
    end = "_prov=" + quote(name)
    pool = {files[k] for k in files if "prov=" not in k and k not in ("taxa_fr", "first")}
    own = {files[k] for k in files if k.endswith(end) and not k.startswith("first")}
    assert len(own) >= 8 and not own & pool
    page = _pressed(browser, levelled, f"#prov={quote(name)}&lvl=1&mix=7")
    got = _tabs(page, name)
    asked = {a for a in page.asked if a.startswith("pool-")}
    heads = {files[k] for k in files if k.endswith("_head")}
    assert (
        asked & own
        and not asked & (pool - heads)
        and not any(pb.ROWS.search("/" + a) for a in asked - own)
    )
    want = ib.open_identify(browser, levelled, "#lvl=1&mix=7")  # the whole pool, then the province
    want.evaluate(f"location.hash = '#prov={quote(name)}&lvl=1&mix=7'")
    want.wait_for_function(f"document.querySelector('#bwhere b').textContent === '{name}'")
    assert got == _tabs(want, name)
    assert page.errors == [] and want.errors == []


def test_another_province_or_none_starts_over_with_its_files(browser, levelled):
    files = json.loads(urlopen(f"{levelled}/map-meta.json").read())["files"]
    page = _pressed(browser, levelled, "#prov=Ontario&lvl=1&mix=7")
    del page.asked[:]
    page.click("#grid .card .ph")  # an open card: its address alone would ask for the whole pool
    page.wait_for_function("location.hash.includes('record=')")
    with page.expect_event("load"):
        page.evaluate("location.hash = location.hash.replace('Ontario', 'Quebec')")
    assert "record=" not in page.url
    _press(page)
    assert files["rows_prov=Quebec"] in page.asked and files["rows"] not in page.asked
    assert not [a for a in page.asked if eb.POOL_FILE.search("/" + a)]
    assert files["rows_prov=Ontario"] not in page.asked and page.inner_text("#bwhere b") == "Quebec"
    want = ib.open_identify(browser, levelled, "#lvl=1&mix=7")
    want.evaluate("location.hash = '#prov=Quebec&lvl=1&mix=7'")
    want.wait_for_function("document.querySelector('#bwhere b').textContent === 'Quebec'")
    for p in (page, want):
        p.wait_for_load_state("networkidle")
    assert page.evaluate(pb.SHOWN) == want.evaluate(pb.SHOWN)
    del page.asked[:]
    pb._where(page)
    with page.expect_navigation():
        page.select_option("#prov", "-1")  # All of Canada
    page.wait_for_function(eb.POOL)
    assert files["rows"] in page.asked and "prov=" not in page.url and page.errors == []


def test_where_opens_with_the_provinces_before_the_records_are_in(browser, levelled):
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors, asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.on("request", lambda r: asked.append(r.url) if "/pool-" in r.url else None)
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.goto(f"{levelled}/identify.html#lvl=1&mix=7")
    page.wait_for_selector("#grid .card .ph img")
    page.wait_for_timeout(2500)  # past the bulk files' wait for the first paint
    cold = [a for a in asked if "first" not in a]
    pb._where(page)
    assert page.get_attribute("#bwhere", "aria-expanded") == "true"
    assert page.evaluate("document.activeElement.id") == "prov"
    names = page.eval_on_selector_all("#prov option", "o => o.map(x => x.textContent)")
    assert names[0] == "All of Canada" and {"Ontario", "Quebec", "Yukon"} <= set(names)
    assert page.is_visible("#wask") and not page.is_visible("#wbox")
    page.keyboard.press("Escape")
    assert page.is_hidden("#pwhere") and page.evaluate("document.activeElement.id") == "bwhere"
    assert page.get_attribute("#bwhere", "aria-expanded") == "false"
    page.click("#bwhere")
    assert [a for a in asked if "first" not in a] == cold == []
    assert page.evaluate("window.__identify") is None

    page.click("#wask")  # the map is asked for: the records come, and the bar's Where with them
    page.wait_for_function("window.__identify")
    page.wait_for_selector("#wbox iframe", state="attached")
    assert page.is_visible("#wbox") and not page.is_visible("#wask")
    assert page.get_attribute("#bwhere", "aria-expanded") == "true"
    assert len(page.query_selector_all("#prov option")) == len(names)

    page.reload()
    page.wait_for_selector("#grid .card .ph img")
    page.click("#bwhere")
    with page.expect_event("load"):
        page.select_option("#prov", label="Ontario")
    page.wait_for_selector("#grid .card .ph img")
    assert "prov=Ontario" in page.url and page.inner_text("#bwhere b") == "Ontario"
    want = ib.open_identify(browser, levelled, "#prov=Ontario&lvl=1&mix=7")
    assert page.inner_text("#tabs") == want.inner_text("#tabs")

    page.set_viewport_size({"width": 390, "height": 800})  # a phone: the sheet's Where part
    page.goto(f"{levelled}/identify.html#lvl=1&mix=7")
    # The press asks for the records, and a pick after they land starts nothing over: they are
    # dropped from Cache Storage, where the desktop steps left them, and never answered.
    page.evaluate("caches.delete('wtid-data')")
    page.route("**/pool-rows.*", lambda r: None)
    page.reload()
    page.wait_for_selector("#grid .card .ph img")
    page.click(".cat.more")
    assert page.evaluate("document.activeElement.id") == "prov"
    assert page.eval_on_selector("#prov", "e => e.getBoundingClientRect().height") >= 44
    with page.expect_event("load"):
        page.select_option("#prov", label="Quebec")
    assert "prov=Quebec" in page.url and page.errors == []


def test_where_before_the_records_shows_the_province_of_an_address_with_another_filter(
    browser, levelled
):
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.route(pb.ROWS, lambda r: None)  # the records this address asks for never land
    page.goto(f"{levelled}/identify.html#prov=Ontario&look=nobody&lvl=1")
    page.wait_for_selector("#bwhere:not([disabled])")
    page.click("#bwhere")
    assert page.eval_on_selector("#prov", "e => e.selectedOptions[0].textContent") == "Ontario"
    with page.expect_event("load"):
        page.select_option("#prov", label="All of Canada")
    assert "prov=" not in page.url and "look=nobody" in page.url


@pytest.fixture(scope="module")
def ranged(tmp_path_factory):
    """`levelled` with range maps, which level 3's count reads."""
    server = pb.national_site(tmp_path_factory.mktemp("province-ranges"), ft.write_ranges)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.mark.parametrize("hash_", ["#lvl=3", "#prov=Ontario&lvl=3"])
def test_the_count_never_dips_while_the_records_load(browser, ranged, hash_):
    """As the BC test of this name: a national page, and one opened at a province."""
    page = ft.late_load(browser, ranged, hash_, "fit|range")
    ft.no_dip(page)
    assert page.errors == []
    page.close()


def test_files_that_land_while_the_maps_province_waits_for_its_own_do_no_harm(browser, ranged):
    """Explore's map names a province before the records land: until the province file is in there
    is no selection, and the files that land meanwhile are drawn with it."""
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors, held = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.route("**/pool-admin1*", lambda r: held.append(r))
    host = """<iframe src="identify.html?embed=1" width="900" height="800"></iframe><script>
setInterval(() => frames[0].postMessage({type: 'wtid-prov', prov: 'Quebec'}, location.origin), 20);
</script>"""
    page.route("**/host.html", lambda r: r.fulfill(body=host, content_type="text/html"))
    page.goto(f"{ranged}/host.html")
    pane = page.frame_locator("iframe")
    pane.locator("#status", has_text="Reading the provinces").wait_for(state="attached")
    frame = page.frames[1]
    frame.wait_for_function("__identify.ranges()")
    page.wait_for_timeout(500)  # the redraws that follow the range file
    assert page.errors == [] and frame.evaluate("__identify.ids()") == []
    held[0].continue_()
    frame.wait_for_function("__identify.ids().length > 0")
    pane.locator("#grid .card").first.wait_for()
    assert page.errors == []
    page.close()
