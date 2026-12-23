"""The national maps follow the province or territory: Identify's Where map and Explore's map show
only that province's records, frame it, and Explore lists it as a removable filter. MapLibre and
deck.gl come from the CDN, so this runs with -m network."""

import numpy as np
import pytest

from what_to_id import page_identify, split_page, tree_page

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_where_browser as wb
from .embeddings_fixture import pool_frame
from .test_split_map_browser import BLANK, HOOK
from .test_tree_browser import stub_taxa

pytestmark = pytest.mark.network
browser = wb.browser
open_where, real_map = wb.open_where, wb.real_map
NAMES = np.repeat(["Quebec", "Manitoba", "British Columbia", None], [10, 10, 30, 10])
# each province's records sit around one point, far from the others
CENTRES = {"Quebec": (-71.2, 46.8), "Manitoba": (-98.0, 50.0), "British Columbia": (-123.0, 49.0)}


ALL = r"^(60 of 60|\d+ in view of 60) records"  # all 60 records, in view or not

# the Identify pane beside Explore's map lists n records (whatever the map's view, which it follows)
CARDS = "n => document.getElementById('identify')?.contentWindow.__identify?.ids().length === n"


class Hooked:
    """A browser whose pages expose every MapLibre map as window.__map."""

    def __init__(self, browser):
        self._browser = browser

    def new_context(self, **kw):
        context = self._browser.new_context(**kw)
        context.add_init_script(HOOK)
        return context

    def new_page(self, **kw):
        page = self._browser.new_page(**kw)
        page.add_init_script(HOOK)
        return page


def national_frame(provinces=True):
    frame = pool_frame(np.arange(1000, 1060))
    if provinces:
        frame["admin1"] = NAMES
        for name, (lon, lat) in CENTRES.items():
            at = frame["admin1"] == name
            frame.loc[at, "lon"] = lon + (frame.loc[at, "lon"] + 123) * 0.5
            frame.loc[at, "lat"] = lat + (frame.loc[at, "lat"] - 49) * 0.5
    return frame


def serve(root, provinces):
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712 if provinces else 7085)
        frame = national_frame(provinces)
        server, _ = ib.serve(root, frame, np.zeros(len(frame), dtype="float32"))
    tree_page.build(root)
    split_page.build(root)
    return server


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    pytest.importorskip("pyarrow")
    server = serve(tmp_path_factory.mktemp("province-map"), True)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def provincial(tmp_path_factory):
    server = serve(tmp_path_factory.mktemp("no-province-map"), False)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def map_frame(page):
    return next(f for f in page.frames if "map.html" in f.url)


def counted(page, text, frame="#map"):
    """Waits for the map's count line, in the iframe `frame` of the page, to match the pattern."""
    page.wait_for_function(
        "([f, t]) => document.querySelector(f)?.contentDocument?.getElementById('count')"
        "?.textContent.match(t)",
        arg=[frame, text],
        timeout=60000,
    )


def framed(frame, name):
    """Waits for the map to rest on the province: its centre in view, a few degrees across."""
    lon, lat = CENTRES[name]
    frame.wait_for_function(
        "([lon, lat]) => { const b = __map.getBounds();"
        " return b.contains([lon, lat]) && b.getEast() - b.getWest() < 10; }",
        arg=[lon, lat],
        timeout=30000,
    )


def test_where_map_shows_and_frames_the_province_and_reload_restores_it(browser, national):
    page, _ = open_where(Hooked(browser), national, "#lvl=all")
    where = "#pwhere iframe"
    counted(page, ALL, where)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("__identify.view()[6].length === 10")
    counted(page, "10 of 60", where)  # the cards' pool for Quebec is 10, the map's count the same
    framed(map_frame(page), "Quebec")
    page.select_option("#prov", label="All of Canada")
    counted(page, ALL, where)  # the map stays on Quebec, the pool is all 60

    page.select_option("#prov", label="Manitoba")
    counted(page, "10 of 60", where)
    page.reload()  # the address restores it, and the map opened after the reload frames it
    page.wait_for_function(eb.POOL + " && __identify.view()[6].length === 10")
    real_map(page)
    page.click("#bwhere")
    counted(page, "10 of 60", where)
    framed(map_frame(page), "Manitoba")
    assert page.errors == []


def explore(browser, base, hash_=""):
    page = Hooked(browser).new_page(viewport={"width": 1400, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub_taxa(page)
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(body=BLANK))
    page.goto(f"{base}/explore.html{hash_}")
    return page


def test_explore_filters_by_the_carried_province_and_clears_it_from_the_chip(browser, national):
    page = explore(browser, national, "#prov=Quebec")
    counted(page, "10 of 60")
    chip = page.frame_locator("#map").locator("#selbar .schip", has_text="Quebec")
    chip.wait_for()
    framed(map_frame(page), "Quebec")
    page.reload()  # the address keeps it
    counted(page, "10 of 60")
    chip.locator(".x").click()
    counted(page, ALL)
    assert page.frame_locator("#map").locator("#selbar").is_hidden()
    page.wait_for_function("!location.hash.includes('prov=')")
    page.reload()
    counted(page, ALL)
    assert page.errors == []


def test_the_phones_province_chip_shows_whole_with_a_remove_control_of_tap_size(browser, national):
    context = Hooked(browser).new_context(
        viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True
    )
    page = context.new_page()
    stub_taxa(page)
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(body=BLANK))
    page.goto(f"{national}/explore.html?view=map#prov=Quebec")
    page.wait_for_selector("#sbc li")
    got = page.evaluate(
        """() => { const li = document.querySelector('#sbc li'), x = li.querySelector('button'),
          c = document.getElementById('sbc').getBoundingClientRect(),
          r = li.getBoundingClientRect(),
          b = x.getBoundingClientRect(), mx = b.x + b.width / 2, my = b.y + b.height / 2,
          hit = (dx, dy) => document.elementFromPoint(mx + dx, my + dy) === x;
          return { whole: r.left >= c.left - 1 && r.right <= c.right + 1,
                   tap: [[-21, -21], [21, -21], [-21, 21], [21, 21]].every(p => hit(...p)) }; }"""
    )
    assert got == {"whole": True, "tap": True}  # the chip fits whole and its x takes a 44 px touch


def test_a_pool_without_provinces_has_no_control_and_ignores_prov(browser, provincial):
    page = ib.open_identify(browser, provincial, "#lvl=all&prov=Quebec")
    page.wait_for_function("__identify.view()[6].length === 60")
    assert page.locator("#prow").is_hidden()
    page = explore(browser, provincial, "#prov=Quebec")
    counted(page, ALL)
    assert page.frame_locator("#map").locator("#selbar .schip").count() == 0
    assert page.frame_locator("#map").locator("#provsec").is_hidden()
    assert page.errors == []


def test_explores_map_picks_the_province_and_its_chip_resets_the_pick(browser, national):
    page = explore(browser, national)
    counted(page, ALL)
    pick = page.frame_locator("#map").locator("#prov")
    assert pick.input_value() == ""
    pick.select_option(label="Quebec")
    counted(page, "10 of 60")
    page.wait_for_function("location.hash.includes('prov=Quebec')")
    framed(map_frame(page), "Quebec")
    page.wait_for_function(CARDS, arg=10)  # Identify beside it lists that province alone
    page.frame_locator("#map").locator("#selbar .schip", has_text="Quebec").locator(".x").click()
    counted(page, ALL)
    page.wait_for_function(CARDS, arg=60)
    assert pick.input_value() == ""
    page.wait_for_function("!location.hash.includes('prov=')")
    page.reload()
    counted(page, ALL)
    assert page.errors == []
    page = explore(browser, national, "#prov=Manitoba")  # a shared link sets the pick
    counted(page, "10 of 60")
    page.wait_for_function(CARDS, arg=10)
    assert page.frame_locator("#map").locator("#prov").input_value() == "Manitoba"
