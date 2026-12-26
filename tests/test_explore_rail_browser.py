"""Explore's filter rail in Chromium: the map's own filter panel as a column left of every pane,
open at 1280 px, folded and remembered, kept as the rail alone while the map pane is hidden, and on
a phone a sheet from the state bar's Filters. Runs offline on the site and stand-ins of
test_explore_home_browser.py."""

import gzip

import numpy as np
import pytest

from what_to_id import split_page, tree_page
from what_to_id.map_points import encode_points
from what_to_id.page_map import render_map

from . import test_explore_home_browser as eh
from .embeddings_fixture import TREE, pool_frame
from .test_tree_browser import serve

browser, site, open_page, map_frame, BLOCK = (
    eh.browser,
    eh.site,
    eh.open_page,
    eh.map_frame,
    eh.BLOCK,
)
SECTIONS = ["selbar", "grpsec", "taxsec", "flagbox", "projbox"]
# the left edge and width of a frame in the page, and of the rail inside the map's frame
BOX = """id => { const r = document.getElementById(id).getBoundingClientRect();
  return [r.left, r.width]; }"""
COUNT = "document.getElementById('count').textContent"


def rail(page):
    return map_frame(page).evaluate(f"({BOX})('side')")


def test_the_rail_is_open_at_1280_left_of_identify_with_its_sections(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    assert rail(page) == [0, 280]
    (mx, mw), (ix, _) = page.evaluate(f"({BOX})('map')"), page.evaluate(f"({BOX})('identify')")
    assert mx == 0 and ix >= mw  # the map's frame, its rail first, then Identify
    ids = frame.evaluate("[...document.querySelectorAll('#side > [id]')].map(e => e.id)")
    assert [i for i in ids if i in SECTIONS] == SECTIONS
    assert frame.is_visible("#grpsec") and frame.is_visible("#taxsec")  # the fixture has no flags
    assert frame.is_hidden("#toggle")  # no drawer button
    assert page.errors == []
    page.close()


def test_a_group_row_filters_identify_and_the_map_and_clear_all_removes_it(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    idf = next(f for f in page.frames if "identify.html" in f.url)
    idf.evaluate("window.got = []; addEventListener('message', e => got.push(e.data))")
    frame.locator("#groups > li").nth(2).locator(".gb").click()  # Aves, the smallest
    frame.wait_for_function(f"{COUNT}.startsWith('30 ')")
    page.wait_for_function("location.hash.includes('groups=Aves')")
    idf.wait_for_function("got.some(d => d.type === 'wtid-selection' && d.sel === 'groups=Aves')")
    name = frame.locator("#groups > li.on .nm").text_content()
    chips = frame.locator("#selbar .chips button")
    assert frame.is_visible("#selbar") and name in chips.first.text_content()
    frame.click("#selbar .lbl button")  # Clear all
    frame.wait_for_function(f"{COUNT}.startsWith('300 ')")
    page.wait_for_function("!location.hash.includes('groups=')")
    assert frame.is_hidden("#selbar")
    assert page.errors == []
    page.close()


def test_the_space_controls_stay_clickable_beside_the_open_rail_with_a_filter_on(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    frame.locator("#groups > li").nth(2).locator(".gb").click()
    frame.wait_for_function(f"{COUNT}.startsWith('30 ')")
    frame.wait_for_selector(".maplibregl-ctrl.area", state="visible")  # Where is on the map
    card = frame.locator(".maplibregl-ctrl.area").bounding_box()
    assert card["x"] >= 280  # beside the rail, not under it
    frame.get_by_role("button", name="Draw", exact=True).click()  # a real click: nothing covers it
    assert frame.is_visible("[data-a=cancel]")
    frame.click("[data-a=cancel]")
    page.close()
    # a phone with the map pane and its filters sheet shut
    page = open_page(browser, f"{site[0]}/explore.html?view=map", width=390)
    frame = map_frame(page)
    frame.get_by_role("button", name="Where", exact=True).click()  # folded on a phone
    frame.get_by_role("button", name="Draw", exact=True).click()
    assert frame.is_visible("[data-a=cancel]")
    assert page.errors == []
    page.close()


def test_the_rail_folds_to_a_strip_and_stays_folded(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    frame.click("#railx")
    frame.wait_for_function("document.documentElement.classList.contains('rail-off')")
    assert rail(page) == [0, 36] and frame.text_content("#railx") == "What"
    assert frame.evaluate("localStorage.getItem('wtid-rail')") == "0"
    page.reload()
    frame = map_frame(page)
    assert rail(page) == [0, 36]
    frame.click("#railx")
    assert rail(page) == [0, 280] and frame.evaluate("localStorage.getItem('wtid-rail')") == "1"
    frame.evaluate("localStorage.removeItem('wtid-rail')")
    assert page.errors == []
    page.close()


def test_with_the_map_hidden_the_rail_stays_and_counts_all_of_bc(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    page.click("[data-p=map]", modifiers=["Shift"])
    page.wait_for_function("document.getElementById('map').classList.contains('rail')")
    frame.wait_for_function("document.documentElement.classList.contains('rail-only')")
    assert page.evaluate(f"({BOX})('map')") == [0, 280] and frame.is_hidden("#map")
    assert frame.evaluate("document.querySelectorAll('#scope button')[1].ariaPressed") == "true"
    # the hidden map still counts: a pick here reaches Identify and the counts follow it
    frame.locator("#groups > li").nth(2).locator(".gb").click()
    frame.wait_for_function(f"{COUNT}.startsWith('30 ')")
    page.wait_for_function("location.hash.includes('groups=Aves')")
    assert frame.locator("#groups > li .gc").all_text_contents() == ["170", "100", "30"]
    page.click("[data-p=map]", modifiers=["Shift"])  # the map back: In view again, and its canvas
    frame.wait_for_function("!document.documentElement.classList.contains('rail-only')")
    assert frame.evaluate("document.querySelectorAll('#scope button')[0].ariaPressed") == "true"
    assert frame.is_visible("#map") and page.evaluate(f"({BOX})('map')")[1] > 600
    assert page.errors == []
    page.close()


def test_with_the_map_hidden_the_folded_rail_keeps_its_what_tab(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    page.click("[data-p=map]", modifiers=["Shift"])
    frame.wait_for_function("document.documentElement.classList.contains('rail-only')")
    frame.click("#railx")
    # folded with the map hidden, the rail takes no width; the state bar's Filters opens it again
    page.wait_for_function("document.getElementById('map').offsetWidth === 0")
    page.click("#sbf")
    page.wait_for_function("document.getElementById('map').classList.contains('sheet')")
    assert frame.is_visible("#railx")
    frame.evaluate("localStorage.removeItem('wtid-rail')")
    assert page.errors == []
    page.close()


def test_on_a_phone_the_rail_is_a_sheet_from_the_state_bars_filters(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html", width=390)
    page.wait_for_function("document.getElementById('identify')")
    assert page.evaluate("!document.getElementById('map')")  # a phone holds one pane, Identify
    page.click("#sbf")
    frame = map_frame(page)
    page.wait_for_function("document.getElementById('map').classList.contains('sheet')")
    x, w = page.evaluate(f"({BOX})('map')")
    assert x == 0 and w == 390 and page.get_attribute("#sbf", "aria-expanded") == "true"
    assert frame.is_visible("#grpsec")
    frame.click("#railx")  # Hide
    page.wait_for_function("!document.getElementById('map').classList.contains('sheet')")
    assert page.is_hidden("#map") and page.get_attribute("#sbf", "aria-expanded") == "false"
    assert frame.evaluate("localStorage.getItem('wtid-rail')") is None  # a phone keeps nothing
    assert page.errors == []
    page.close()


def test_with_storage_blocked_the_rail_opens_and_folds(browser, site):
    page = open_page(browser, "about:blank")
    page.add_init_script(BLOCK)
    page.goto(f"{site[0]}/explore.html")
    frame = map_frame(page)
    assert rail(page) == [0, 280]
    frame.click("#railx")
    assert rail(page) == [0, 36]
    frame.click("#railx")
    frame.locator("#groups > li").nth(2).locator(".gb").click()
    frame.wait_for_function(f"{COUNT}.startsWith('30 ')")
    assert page.errors == []
    page.close()


DROP = """([name, text]) => {
  const dt = new DataTransfer();
  dt.items.add(new File([text], name, {type: 'application/geo+json'}));
  document.getElementById('map').dispatchEvent(
    new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true}));
}"""
SQUARE = (
    '{"type":"Feature","properties":{},"geometry":{"type":"Polygon","coordinates":'
    "[[[-125,48],[-120,48],[-120,52],[-125,52],[-125,48]]]}}"
)


def test_a_dropped_or_uploaded_area_is_one_named_chip_and_a_non_polygon_is_refused(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    note = frame.locator(".anote")
    idf = next(f for f in page.frames if "identify.html" in f.url)
    idf.evaluate("window.got = []; addEventListener('message', e => got.push(e.data))")
    frame.evaluate(DROP, ["wells.geojson", '{"type":"Point","coordinates":[-123,49]}'])
    note.wait_for(state="visible")
    assert "Point, not a Polygon or MultiPolygon" in note.text_content()
    assert "area=" not in frame.evaluate("location.hash")
    frame.evaluate(DROP, ["park.geojson", SQUARE])
    idf.wait_for_function("got.some(d => d.type === 'wtid-area' && d.area)")  # synced to Identify
    frame.wait_for_function("location.hash.includes('area=')")
    page.wait_for_function("document.querySelectorAll('#sbc li').length === 1")
    assert page.locator("#sbc li").all_text_contents() == ["park.geojson×"]
    frame.locator("[data-a=clear]").click()
    frame.wait_for_function("!location.hash.includes('area=')")
    frame.locator(".afile input").set_input_files(
        {"name": "up.geojson", "mimeType": "application/geo+json", "buffer": SQUARE.encode()}
    )
    page.wait_for_function("document.getElementById('sbc').textContent.includes('up.geojson')")
    assert page.errors == []
    page.close()


@pytest.fixture(scope="module")
def tree_site(tmp_path_factory):
    """The real map beside the taxonomy tree."""
    root = tmp_path_factory.mktemp("explore-rail-tree")
    blobs, meta = encode_points(pool_frame(range(1, 301)), TREE)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / "map.html").write_text(render_map(meta, freeze=None))
    (root / "embeddings.html").write_text("<!doctype html><title>stand-in photo space</title>")
    tree_page.build(root)
    split_page.build(root)
    server, url = serve(root)
    yield url
    server.shutdown()


def test_with_the_map_hidden_the_tree_counts_what_the_rail_keeps(browser, tree_site):
    page = open_page(browser, f"{tree_site}/explore.html?view=tree-only#months=8")
    page.wait_for_function("document.getElementById('map')?.classList.contains('rail')")
    frame = next(f for f in page.frames if "map.html" in f.url)
    frame.wait_for_function(f"/^\\d+ of 300 /.test({COUNT})")
    kept = frame.evaluate(COUNT).split()[0]
    tree = page.frame_locator("#tree")
    page.locator("#sbc li", has_text="August").wait_for()  # the bar shows the filter as applied
    assert kept != "300" and page.locator("#site-held").inner_text() == ""
    tree.locator("#outline .tc", has_text=f"{kept} ·").first.wait_for()
    page.click("#sbx")  # Clear filters: the whole table again
    tree.locator("#outline .tc", has_text="300 ·").first.wait_for()
    assert page.errors == []
    page.close()


def test_on_a_phone_the_tree_counts_what_the_filters_sheet_keeps(browser, tree_site):
    page = open_page(browser, f"{tree_site}/explore.html?view=tree-only#months=8", width=390)
    tree = page.frame_locator("#tree")
    tree.locator("#outline .tc", has_text="300 ·").first.wait_for()  # no map frame, no counts
    assert page.evaluate("!document.getElementById('map')")
    page.click("#sbf")  # the sheet is the map's frame, and the bar then shows its count and chips
    page.wait_for_function("document.querySelectorAll('#sbc li').length === 1")
    kept = page.inner_text("#sbn").split()[0]
    assert kept != "300"
    tree.locator("#outline .tc", has_text=f"{kept} ·").first.wait_for()
    assert page.errors == []
    page.close()


def test_a_lasso_cleared_while_the_map_is_hidden_no_longer_cuts_the_tree(browser, tree_site):
    page = open_page(browser, f"{tree_site}/explore.html?view=map-space-tree")
    tree = page.query_selector("#tree").content_frame()
    root = "document.querySelector('#outline .tc')?.textContent.trim().startsWith('%s ')"
    tree.wait_for_function(root % 300)
    space = page.query_selector("#space").content_frame()
    keep = """ids => parent.postMessage(
      {type: 'wtid-keep', ids: ids && new Uint32Array(ids), view: false}, location.origin)"""
    space.evaluate(keep, list(range(1, 11)))  # the photo space's lasso keeps ten records
    tree.wait_for_function(root % 10)
    page.click("[data-p='map']")  # the map's frame is now the rail
    page.wait_for_function("document.getElementById('map').classList.contains('rail')")
    space.evaluate(keep, None)  # lasso cleared: the rail hears it, hidden pane or not
    page.wait_for_function("document.getElementById('sbn').textContent === '300 of 300'")
    page.click("[data-p='space']")  # the tree alone, counted by the rail
    page.wait_for_function("document.getElementById('space').hidden")
    tree.wait_for_function(root % 300)
    assert page.errors == []
    page.close()


# 300 records: 100 in Nova Scotia, 150 in Ontario, 50 with no province
PROV = np.repeat(["Nova Scotia", "Ontario", None], [100, 150, 50])
ROWS = "[...document.querySelectorAll('#outline .tc')].map(e => e.textContent.trim())"
ROOT = "document.querySelector('#outline .tc')?.textContent.trim().startsWith('%s ')"
# every frame keeps the last counts it was sent
HEARD = """addEventListener('message', e => {
  if (e.data && e.data.type === 'wtid-counts') window.__counts = e.data; })"""


@pytest.fixture(scope="module")
def prov_site(tmp_path_factory):
    """A national site: the real map beside the taxonomy tree, the pool naming provinces."""
    root = tmp_path_factory.mktemp("explore-rail-prov")
    blobs, meta = encode_points(pool_frame(range(1, 301)).assign(admin1=PROV), TREE)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / "map.html").write_text(render_map(meta, freeze=None))
    (root / "embeddings.html").write_text("<!doctype html><title>stand-in photo space</title>")
    tree_page.build(root)
    split_page.build(root)
    server, url = serve(root)
    yield url, meta
    server.shutdown()


def watched(browser, url, width=1280, block=None, body=None):
    """The page and the paths it asked the site for; ``block`` fails one, or answers ``body``."""
    page = open_page(browser, "about:blank", width=width)
    page.add_init_script(HEARD)
    asked = []
    page.on("request", lambda r: asked.append(r.url.rsplit("/", 1)[-1]))
    if block:
        page.route(f"**/{block}", lambda r: r.fulfill(body=body) if body else r.abort())
    page.goto(url)
    return page, asked


def test_on_a_phone_the_tree_counts_a_province_without_the_record_pools(browser, prov_site):
    url, meta = prov_site
    page, asked = watched(browser, f"{url}/explore.html?view=tree-only#prov=Ontario", width=390)
    tree = page.query_selector("#tree").content_frame()
    tree.wait_for_function(ROOT % 150)
    page.wait_for_function("document.getElementById('site-held')?.hidden")  # Where is applied
    assert page.evaluate("!document.getElementById('map')")
    assert meta["files"]["taxa_prov"] in asked
    assert not [a for a in asked if a in [s["file"] for s in meta["shards"]] or "admin1" in a]
    phone = tree.evaluate(ROWS)
    page.close()
    # the map's frame (the rail, at 1280 px) counts the same records
    page, _ = watched(browser, f"{url}/explore.html?view=tree-only#prov=Ontario")
    tree = page.query_selector("#tree").content_frame()
    tree.wait_for_function("window.__counts?.total === 150")
    tree.wait_for_function(ROOT % 150)
    assert tree.evaluate(ROWS) == phone and len(phone) > 1
    assert page.errors == []
    page.close()


def test_a_province_with_another_filter_keeps_the_frames_counts(browser, prov_site):
    page, _ = watched(browser, f"{prov_site[0]}/explore.html?view=tree-only#prov=Ontario&months=8")
    tree = page.query_selector("#tree").content_frame()
    tree.wait_for_function("window.__counts?.total > 0 && window.__counts.total < 150")
    tree.wait_for_function(ROOT % tree.evaluate("window.__counts.total"))  # Ontario's in August
    assert page.errors == []
    page.close()


def test_on_a_phone_a_province_with_another_filter_counts_every_record_and_says_so(
    browser, prov_site
):
    held = {"months=8": "Where, When.", "months=8&user=x": "Where, When, Who."}
    for more, names in held.items():  # no frame to apply them, so none is applied and each is named
        url = f"{prov_site[0]}/explore.html?view=tree-only#prov=Ontario&{more}"
        page, asked = watched(browser, url, width=390)
        tree = page.query_selector("#tree").content_frame()
        tree.wait_for_function(ROOT % 300)
        page.wait_for_function("document.getElementById('site-held')?.textContent")
        page.wait_for_function(
            f"document.getElementById('site-held').textContent.endsWith('{names}')"
        )
        page.wait_for_timeout(300)  # nothing late swaps the province's counts in
        assert tree.evaluate(ROOT % 300) and not [a for a in asked if "taxa-prov" in a]
        assert page.errors == []
        page.close()


def test_on_a_phone_the_tree_alone_names_the_filters_no_pane_applies(browser, prov_site):
    for at, names in (("months=8", "When."), ("groups=Aves", "What.")):
        page, _ = watched(browser, f"{prov_site[0]}/explore.html?view=tree-only#{at}", width=390)
        page.query_selector("#tree").content_frame().wait_for_function(ROOT % 300)
        page.wait_for_function(
            f"document.getElementById('site-held')?.textContent.endsWith('{names}')"
        )
        assert at in page.evaluate("location.hash") and page.errors == []
        page.close()
    # with the map's frame (the rail, at 1280 px) the tree follows it, so nothing is held
    page, _ = watched(browser, f"{prov_site[0]}/explore.html?view=tree-only#months=8")
    tree = page.query_selector("#tree").content_frame()
    tree.wait_for_function("window.__counts?.total > 0 && window.__counts.total < 300")
    assert page.evaluate("document.getElementById('site-held')?.hidden !== false")
    page.close()


def test_the_standalone_tree_counts_the_addresss_province(browser, prov_site):
    page, asked = watched(browser, f"{prov_site[0]}/tree.html#prov=Nova+Scotia&months=8")
    page.wait_for_function(ROOT % 100)
    assert page.inner_text("#site-held").endswith("not applied here: When.")
    assert "prov=Nova+Scotia" in page.evaluate("location.hash")
    assert not [a for a in asked if a in [s["file"] for s in prov_site[1]["shards"]]]
    page.evaluate("location.hash = 'prov=Atlantis'")  # no such province: every record, and said
    page.wait_for_function(ROOT % 300)
    page.wait_for_function("document.getElementById('site-held').textContent.includes('Where')")
    page.evaluate("location.hash = ''")
    page.wait_for_function("document.getElementById('site-held').hidden")
    assert page.evaluate(ROOT % 300) and page.errors == []
    page.close()


def test_without_the_province_file_the_tree_counts_every_record_and_says_so(
    browser, prov_site, tree_site
):
    url, meta = prov_site  # the file fails, then lacks its rows; then a pool naming no province
    name, short = meta["files"]["taxa_prov"], gzip.compress(b'{"total":[100,150,50]}')
    for site, block, body in ((url, name, None), (url, name, short), (tree_site, None, None)):
        for path in ("explore.html?view=tree-only", "tree.html"):
            at = f"{site}/{path}#prov=Ontario"
            page, asked = watched(browser, at, width=390, block=block, body=body)
            tree = page.query_selector("#tree").content_frame() if "explore" in path else page
            tree.wait_for_function(ROOT % 300)
            page.wait_for_function("document.getElementById('site-held')?.textContent")
            assert page.inner_text("#site-held").endswith("not applied here: Where.")
            assert block or not [a for a in asked if "prov" in a]
            assert page.errors == []
            page.close()


@pytest.fixture(scope="module")
def two_files(tmp_path_factory):
    """A national site whose map reads 60 recent records first, then 240 older ones."""
    tmp_path = tmp_path_factory.mktemp("explore-rail-two")
    old = np.arange(300) % 5 > 0
    pool = pool_frame(range(1, 301)).assign(admin1=PROV)
    pool.loc[old, "observed_on"] = "2020-08-15"
    blobs, meta = encode_points(pool, TREE)
    for name, blob in blobs.items():
        (tmp_path / name).write_bytes(blob)
    (tmp_path / "map.html").write_text(render_map(meta, freeze=None))
    tree_page.build(tmp_path)
    split_page.build(tmp_path)
    assert [s["n"] for s in meta["shards"]] == [60, 240]
    server, url = serve(tmp_path)
    yield url, meta
    server.shutdown()


def crumbs(words):
    return f"document.getElementById('crumbs').textContent.includes({words!r})"


def test_the_tree_never_shows_a_part_loaded_count_as_the_whole(browser, two_files):
    (url, meta), note, held = two_files, crumbs("Loading older records"), []
    for at, want in (("", 300), ("#prov=Ontario", 150), ("#groups=Aves", 0)):
        page = open_page(browser, "about:blank", width=1440)
        page.add_init_script(HEARD)
        page.route(f"**/{meta['shards'][1]['file']}", lambda r: held.append(r))
        page.goto(f"{url}/explore.html?view=map-tree{at}")
        tree = page.query_selector("#tree").content_frame()
        tree.wait_for_function("window.__counts?.more && window.__counts.total > 0")
        page.wait_for_timeout(200)
        some = tree.evaluate("window.__counts.total")
        assert 0 < some < 60 or not at
        assert tree.evaluate(ROOT % (want or some))
        assert tree.evaluate(note) == (not want)
        held.pop().continue_()
        tree.wait_for_function("window.__counts.more === false")
        tree.wait_for_function(f"!{note}")
        assert tree.evaluate(ROOT % tree.evaluate("window.__counts.total"))
        assert page.errors == []
        page.close()


@pytest.mark.parametrize("at,want", [("", 300), ("#prov=Ontario", 150), ("#groups=Aves", 0)])
def test_the_tree_says_when_the_map_could_not_load_every_record(browser, two_files, at, want):
    url, meta = two_files
    page = open_page(browser, "about:blank", width=1440)
    page.add_init_script(HEARD)
    page.route(f"**/{meta['shards'][1]['file']}", lambda r: r.abort())
    page.goto(f"{url}/explore.html?view=map-tree{at}")
    tree = page.query_selector("#tree").content_frame()
    tree.wait_for_function("window.__counts?.failed === true")
    page.wait_for_timeout(200)
    assert tree.evaluate(ROOT % (want or tree.evaluate("window.__counts.total")))
    assert tree.evaluate(crumbs("Some records did not load")) == (not want)
    assert not tree.evaluate(crumbs("Loading older records"))
    assert page.query_selector("#map").content_frame().inner_text("#more") == ""
    page.close()


def test_without_the_province_file_the_tree_shows_the_maps_counts_so_far(browser, two_files):
    url, meta = two_files
    held = []
    page = open_page(browser, "about:blank", width=1440)
    page.add_init_script(HEARD)
    page.route(f"**/{meta['files']['taxa_prov']}", lambda r: r.abort())
    page.route(f"**/{meta['shards'][1]['file']}", lambda r: held.append(r))
    page.goto(f"{url}/explore.html?view=map-tree#prov=Ontario")
    tree = page.query_selector("#tree").content_frame()
    tree.wait_for_function("window.__counts?.more && window.__counts.total > 0")
    tree.wait_for_function(crumbs("Loading older records"))
    assert tree.evaluate(ROOT % tree.evaluate("window.__counts.total"))
    held.pop().continue_()
    tree.wait_for_function(ROOT % 150)
    assert not tree.evaluate(crumbs("Loading older records"))
    page.close()
