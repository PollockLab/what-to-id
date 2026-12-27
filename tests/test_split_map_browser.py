"""The real map in the split view, picked from the tree: MapLibre and deck.gl come from the CDN, so
this runs with -m network. The basemap is a blank style, so no tiles load."""

import functools
import http.server
import os
import shutil
import subprocess
import sys
import threading

import pytest

from what_to_id import split_page, tree_page
from what_to_id.map_points import encode_points
from what_to_id.page_map import render_map

from . import test_embeddings_browser as eb
from .embeddings_fixture import TREE, pool_frame
from .test_tree_browser import stub_taxa

pytestmark = pytest.mark.network
browser = eb.browser
PAD = 40  # map.js fitTo's padding

# Taxon 6 keeps two records far apart, Taxon 4 one; the rest go to their genus siblings
SPREAD = [(-124.0, 48.6), (-122.5, 49.4)]
ONE = (-123.2, 49.1)
BLANK = '{"version":8,"sources":{},"layers":[]}'
# every MapLibre map a frame makes, so the test can project points with it
HOOK = """(() => { let lib; Object.defineProperty(window, 'maplibregl', {configurable: true,
  get: () => lib, set: v => { const M = v.Map; v.Map = class extends M {
    constructor(o) { super(o); window.__map = this; } }; lib = v; }}); })()"""


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("split-map")
    pool = pool_frame(range(1, 301))
    six, four = pool.index[pool.taxon_id == 1006], pool.index[pool.taxon_id == 1004]
    pool.loc[six[2:], ["taxon_id", "taxon_name"]] = [1005, "Taxon 5"]
    pool.loc[four[1:], ["taxon_id", "taxon_name"]] = [1003, "Taxon 3"]
    pool.loc[six[:2], ["lon", "lat"]] = SPREAD
    pool.loc[four[:1], ["lon", "lat"]] = [ONE]
    pool["pos_acc"] = [50 if i % 2 else 5000 for i in range(300)]  # 150 within 100 m
    blobs, meta = encode_points(pool, TREE)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / "map.html").write_text(render_map(meta, freeze=None))
    tree_page.build(root)
    split_page.build(root)
    yield from serve(root)


def serve(root):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="module")
def national(site, tmp_path_factory):
    """The same site with explore.html built as map.yml's canada-map does: place 6712, no index."""
    root = tmp_path_factory.mktemp("split-map-national")
    src = max(
        tmp_path_factory.getbasetemp().glob("split-map[0-9]*"), key=lambda p: p.stat().st_mtime
    )
    shutil.copytree(src, root, dirs_exist_ok=True)
    env = {**os.environ, "WHAT_TO_ID_PLACE_ID": "6712"}
    subprocess.run(
        [sys.executable, "-m", "what_to_id.split_page", "--out", str(root)], env=env, check=True
    )
    yield from serve(root)


@pytest.mark.parametrize(("name", "points"), [("Taxon 6", SPREAD), ("Taxon 4", [ONE])])
def test_a_tiny_taxon_picked_in_the_tree_fits_the_map_pane(browser, site, name, points):
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub_taxa(page)
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(body=BLANK))
    page.add_init_script(HOOK)
    page.goto(f"{site}/explore.html")
    page.wait_for_function(
        "() => { const d = document.getElementById('map')?.contentDocument;"
        " return d && /^300 of 300/.test(d.getElementById('count').textContent); }",
        timeout=60000,
    )
    tree = next(f for f in page.frames if "tree.html" in f.url)
    left = next(f for f in page.frames if "map.html" in f.url)
    tree.locator("#q").fill(name)
    tree.locator("#sugg li").first.wait_for()
    tree.locator("#q").press("Enter")
    left.wait_for_function(
        f"/^{len(points)} of 300/.test(document.getElementById('count').textContent)"
    )
    left.wait_for_function("window.__map && !__map.isMoving()", polling=200)
    left.wait_for_timeout(300)
    got = left.evaluate(
        "pts => { const c = __map.getContainer(); return {w: c.clientWidth, h: c.clientHeight,"
        " win: innerWidth, at: pts.map(p => [__map.project(p).x, __map.project(p).y])}; }",
        points,
    )
    assert got["w"] <= got["win"] < 1400  # the map pane of the split, not the window
    xs, ys = [x for x, _ in got["at"]], [y for _, y in got["at"]]
    assert min(xs) >= PAD - 1 and max(xs) <= got["w"] - PAD + 1, got
    assert min(ys) >= PAD - 1 and max(ys) <= got["h"] - PAD + 1, got
    # the points' box is centred, a single point in the middle
    assert abs((min(xs) + max(xs)) / 2 - got["w"] / 2) < 2, got
    assert abs((min(ys) + max(ys)) / 2 - got["h"] / 2) < 2, got
    assert page.errors == []
    page.close()


def test_an_accuracy_choice_sent_by_the_other_frame_reaches_the_map(browser, site):
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub_taxa(page)
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(body=BLANK))
    page.goto(f"{site}/explore.html")
    page.wait_for_function(
        "() => { const d = document.getElementById('map')?.contentDocument;"
        " return d && /^300 of 300/.test(d.getElementById('count').textContent); }",
        timeout=60000,
    )
    left = next(f for f in page.frames if "map.html" in f.url)
    page.evaluate(
        "document.querySelector('#map').contentWindow.postMessage("
        "{type: 'wtid-selection', sel: 'acc=100'}, location.origin)"
    )
    left.wait_for_function("/^150 of 300/.test(document.getElementById('count').textContent)")
    assert left.locator("#accr").input_value() == "3"
    assert left.locator("#accr").get_attribute("aria-valuetext") == "Within 100 m"
    assert page.errors == []
    page.close()


def test_the_tree_counts_what_the_map_keeps_as_its_dates_change(browser, site):
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub_taxa(page)
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(body=BLANK))
    page.goto(f"{site}/explore.html")
    page.wait_for_function(
        "() => { const d = document.getElementById('map')?.contentDocument;"
        " return d && /^300 of 300/.test(d.getElementById('count').textContent); }",
        timeout=60000,
    )
    left = next(f for f in page.frames if "map.html" in f.url)
    root = (
        "n => document.getElementById('tree').contentDocument.querySelector('#outline .tc')"
        "?.textContent.split(' ')[0] === n"
    )
    page.wait_for_function(root, arg="300")
    page.evaluate("location.hash = '#from=2026-09-01'")  # the fixture's records run Aug 1 to Sep 29
    left.wait_for_function("!/^300 of/.test(document.getElementById('count').textContent)")
    kept = left.evaluate("document.getElementById('count').textContent.split(' ')[0]")
    assert 0 < int(kept) < 300
    page.wait_for_function(root, arg=kept)
    page.evaluate("location.hash = ''")
    page.wait_for_function(root, arg="300")
    assert page.errors == []
    page.close()


def explore(browser, site, query=""):
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub_taxa(page)
    page.add_init_script(HOOK)
    page.route("https://api.inaturalist.org/v1/users/**", lambda r: r.fulfill(json={"results": []}))
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(body=BLANK))
    page.asked = []
    page.on("request", lambda r: page.asked.append(r.url))
    page.goto(f"{site}/explore.html{query}")
    page.wait_for_function(
        "() => { const d = document.getElementById('map')?.contentDocument;"
        " return d && /^300 of 300/.test(d.getElementById('count').textContent); }",
        timeout=60000,
    )
    return page, next(f for f in page.frames if "map.html" in f.url)


def test_the_search_box_picks_a_taxon_in_the_map_as_its_own_box_does(browser, site):
    page, left = explore(browser, site)
    page.fill("#sq", "taxon 6")
    page.locator("#sg li").nth(1).wait_for()
    first = page.locator("#sg li").first.inner_text()
    assert first.startswith("Taxon") and "Taxon 6" in first
    assert "Photos like" in page.locator("#sg li").last.inner_text()
    page.press("#sq", "Enter")
    left.wait_for_function("/^2 of 300/.test(document.getElementById('count').textContent)")
    page.wait_for_function("location.hash.includes('taxa=1006')")  # the split page holds the hash
    assert left.locator("#selbar li", has_text="Taxon 6").count() == 1
    assert page.locator("#sq").input_value() == ""
    assert left.locator("#selbar li", has_text="Photo search").count() == 0
    assert page.errors == []
    page.close()


def test_without_an_index_the_box_keeps_the_map_picks_and_drops_the_photo_search(browser, national):
    page, left = explore(browser, national, "?q=hummingbird")  # an old link with a photo search
    assert page.locator("#sf button[type=submit]").count() == 0
    assert "photo" not in page.locator("#sq").get_attribute("placeholder")
    assert page.locator("#sm").inner_text() == ""
    page.fill("#sq", "taxon 6")
    page.locator("#sg li").first.wait_for()
    assert "Taxon 6" in page.locator("#sg li").first.inner_text()
    assert "Photos like" not in page.locator("#sg").inner_text()
    page.press("#sq", "Enter")
    page.wait_for_function("location.hash.includes('taxa=1006')")
    assert not [u for u in page.asked if "/atlas/" in u] and page.errors == []
    page.close()


def test_the_search_box_sets_the_map_user_from_a_login_and_offers_no_project_without_a_file(
    browser, site
):
    page, left = explore(browser, site)
    page.fill("#sq", "https://www.inaturalist.org/projects/bc-rarities")
    page.wait_for_timeout(500)
    assert page.locator("#sg li").count() == 1  # the map has no project file, so none to add
    page.fill("#sq", "@birder")
    page.locator("#sg li").nth(1).wait_for()
    assert "@birder" in page.locator("#sg li").first.inner_text()
    page.press("#sq", "Enter")
    page.wait_for_function("location.hash.includes('user=birder')")
    assert left.locator("#usrname").input_value() == "birder"
    assert page.errors == []
    page.close()


def in_view(left, points):
    left.wait_for_function("window.__map && !__map.isMoving()", polling=200)
    left.wait_for_timeout(300)
    return left.evaluate(
        "pts => { const b = __map.getBounds(); return pts.every(p => b.contains(p)); }", points
    )


def test_a_taxon_from_the_search_box_fits_the_map_until_the_viewer_moves_it(browser, site):
    page, left = explore(browser, site)
    zoom = left.locator(".zoomrec")
    page.fill("#sq", "taxon 6")
    page.locator("#sg li").nth(1).wait_for()
    page.press("#sq", "Enter")
    left.wait_for_function("/^2 of 300/.test(document.getElementById('count').textContent)")
    assert in_view(left, SPREAD) and left.evaluate("__map.getZoom()") > 7
    assert zoom.is_hidden()
    box = left.locator("#map").bounding_box()  # the viewer drags the map off the records
    # Far enough without the fling that only a quick release adds.
    page.mouse.move(box["x"] + box["width"] * 0.9, box["y"] + box["height"] * 0.9)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.3, box["y"] + box["height"] * 0.3, steps=8)
    page.mouse.up()  # released over the canvas, not the Where control at the top left
    assert not in_view(left, [ONE])
    page.fill("#sq", "taxon 4")
    page.locator("#sg li").nth(1).wait_for()
    page.press("#sq", "Enter")
    left.wait_for_function("document.querySelectorAll('#selbar li').length === 2")
    zoom.wait_for(state="visible")
    assert not in_view(left, [ONE])  # the map stays where the viewer put it
    zoom.click()
    assert in_view(left, [ONE]) and zoom.is_hidden()


def test_the_accuracy_slider_steps_through_the_known_classes_and_unknown_is_a_chip(browser, site):
    page, left = explore(browser, site)
    count = "n => document.getElementById('count').textContent.startsWith(n + ' of 300')"
    left.locator("#accr").fill("3")
    left.wait_for_function(count, arg="150")
    assert left.locator("#accr").get_attribute("aria-valuetext") == "Within 100 m"
    page.wait_for_function("location.hash.includes('acc=100')")
    left.locator("#accr").fill("1")
    left.wait_for_function(count, arg="300")
    assert left.locator("#acc .on").inner_text() == "Known"
    unknown = left.locator("#acclbl button", has_text="Unknown only")
    unknown.click()  # every fixture record reports an accuracy
    left.wait_for_function(count, arg="0")
    assert unknown.get_attribute("aria-pressed") == "true"
    assert left.locator("#accr").input_value() == "0"
    left.locator("#accr").fill("4")  # the slider leaves unknown
    left.wait_for_function("document.getElementById('accr').ariaValueText === 'Within 10 m'")
    assert unknown.get_attribute("aria-pressed") == "false"
    assert page.errors == []
    page.close()
