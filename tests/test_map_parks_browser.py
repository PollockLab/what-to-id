"""The park list each site's map gets, in Chromium over write_map's own output: Canada's page reads
the national list and a park outside BC narrows the records to those inside it; BC's page reads
BC's list alone. The map and iNaturalist are the stand-ins of test_map_resolved_browser.py."""

import functools
import http.server
import sys
import threading
from pathlib import Path

import numpy as np
import pytest

from what_to_id.map_parks import PARKS_NAME, parks_blob, parks_version, read_parks
from what_to_id.page_map import write_map

from . import test_embeddings_browser as eb
from .embeddings_fixture import TREE, pool_frame
from .test_map_resolved_browser import open_map

browser = eb.browser
INSIDE, N = 7, 40
ASSETS = Path(__file__).parents[1] / "src" / "what_to_id" / "map_assets"
# MapLibre's own rules for a control and its corner, which the stand-in map leaves out
MAPLIBRE = (
    ".maplibregl-ctrl{transform:translate(0)}"
    ".maplibregl-ctrl-top-left{position:absolute;z-index:2;top:0;left:0}"
)
CORNER = """() => { const c = document.createElement('div'), a = document.querySelector('.area');
  c.className = 'maplibregl-ctrl-top-left'; a.parentNode.appendChild(c); c.appendChild(a); }"""
# the open list's box, the screen's height, and what is on top at a grid of points over the list
# (its rounded corners aside) and at the legend's middle
LIST = """() => { const p = document.querySelector('.apanel'), b = p.getBoundingClientRect(),
  out = [];
  for (let i = 1; i < 10; i++) for (let j = 1; j < 10; j++) {
    const e = document.elementFromPoint(b.left + b.width * i / 10, b.top + b.height * j / 10);
    if (!p.contains(e)) out.push(e ? e.className || e.tagName : 'off the screen'); }
  const g = document.querySelector('.lvleg'), l = g.getBoundingClientRect(),
    at = [l.left + l.width / 2, l.top + l.height / 2];
  g.style.pointerEvents = 'auto';  // else a point on the legend's gaps passes through it
  return { top: b.top, bottom: b.bottom, screen: innerHeight, over: [...new Set(out)],
    legend: at[1] > b.top && at[1] < b.bottom && p.contains(document.elementFromPoint(...at)),
    last: document.querySelector('.alist').lastElementChild.getBoundingClientRect().bottom }; }"""


def banff():
    """Banff's key, and INSIDE points well inside its boundary (even-odd, as the page tests)."""
    sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
    from ca_parks import decode_rings

    row = next(r for r in read_parks(parks_blob(False))["parks"] if r[1] == "Banff National Park")
    rings = [np.array(r).reshape(-1, 2) for r in decode_rings(row[5])]

    def inside(x, y):
        odd = False
        for p in rings:
            q = np.roll(p, -1, axis=0)
            cut = (p[:, 1] > y) != (q[:, 1] > y)
            at = p[cut, 0] + (y - p[cut, 1]) * (q[cut, 0] - p[cut, 0]) / (q[cut, 1] - p[cut, 1])
            odd ^= bool((at > x).sum() % 2)
        return odd

    w, s, e, n = row[4]
    rng, pts = np.random.default_rng(1), []
    while len(pts) < INSIDE:
        x, y = rng.uniform(w, e), rng.uniform(s, n)
        if all(inside(x + dx, y + dy) for dx in (-0.02, 0, 0.02) for dy in (-0.02, 0, 0.02)):
            pts.append((x, y))
    return row[0], pts


@pytest.fixture(scope="module")
def sites(tmp_path_factory):
    key, pts = banff()
    pool = pool_frame(range(1, N + 1))  # the rest sit near Vancouver
    pool.loc[: INSIDE - 1, ["lon", "lat"]] = pts
    servers, urls = [], {}
    for place in (6712, 7085):
        root = tmp_path_factory.mktemp(f"map-parks-{place}")
        write_map(root, pool, tree=TREE, place_id=place)

        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Quiet, directory=str(root))
        )
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        urls[place] = (f"http://127.0.0.1:{server.server_port}/map.html?standalone=1", root)
    yield key, urls
    for server in servers:
        server.shutdown()


def count(page, n):
    page.wait_for_function(
        "n => (document.getElementById('count').textContent || '').startsWith(n + ' ')", arg=str(n)
    )


def rows(page, text):
    """The picker's rows for the text: [name, tag] each."""
    box = page.get_by_role("combobox", name="protected areas")
    box.focus()
    box.fill(text)
    # the list is read on first use; after that a new text redraws the rows at once
    page.wait_for_function(
        "document.querySelector('[role=option]')"
        " || document.querySelector('.amore').textContent.startsWith('No park')"
    )
    return page.eval_on_selector_all(
        "[role=option]",
        "e => e.map(x => ['.anm', '.akind'].map(c => x.querySelector(c).textContent))",
    )


def test_canadas_map_lists_every_province_and_a_park_outside_bc_narrows_the_records(browser, sites):
    key, urls = sites
    url, root = urls[6712]
    assert (root / PARKS_NAME).read_bytes() == parks_blob(False)
    assert f"{PARKS_NAME}?v={parks_version(parks_blob(False))}" in (root / "map.html").read_text()
    page = open_map(browser, url)
    count(page, N)
    assert ["Banff National Park", "AB"] in rows(page, "banff")
    # a BC park shows its province here, not BC's own short tag
    assert ["Garibaldi Park", "BC"] in rows(page, "garibaldi")
    # two parks of one name in one province show what kind each is
    assert sorted(tag for _, tag in rows(page, "elgin west channel lands")) == [
        "Conservation Area, ON",
        "Municipal Heritage/Natural Area, ON",
    ]
    assert rows(page, "parc national banff") == [["Banff National Park", "AB"]]
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    count(page, INSIDE)
    page.wait_for_function("k => location.hash.includes('bcpark=' + k)", arg=key)
    assert page.eval_on_selector_all(".achip", "e => e.map(c => c.firstChild.textContent)") == [
        "Banff National Park"
    ]
    # the same park from a link
    linked = open_map(browser, url, "#bcpark=" + key)
    count(linked, INSIDE)
    assert page.errors == linked.errors == []


def test_bcs_map_still_gets_bcs_list_only(browser, sites):
    key, urls = sites
    url, root = urls[7085]
    assert (root / PARKS_NAME).read_bytes() == parks_blob()
    page = open_map(browser, url)
    count(page, N)
    assert ["Garibaldi Park", "PP"] in rows(page, "garibaldi")
    assert rows(page, "banff") == []
    # a link to a park outside BC names a park this page does not have
    linked = open_map(browser, url, "#bcpark=" + key)
    linked.wait_for_function(
        "document.querySelector('.anote').textContent.includes('Could not restore')"
    )
    assert linked.get_by_role("button", name=f"Remove BC park {key}", exact=True).first.is_visible()
    assert page.errors == linked.errors == []


def test_the_national_list_ends_in_the_map_with_its_credit_and_bcs_shows_none(browser, sites):
    _, urls = sites
    page = open_map(browser, urls[6712][0])
    count(page, N)
    page.add_style_tag(content=MAPLIBRE)
    page.evaluate(CORNER)
    assert rows(page, "a")
    # closed, the credit is one line, so the rows keep the room
    assert page.evaluate("document.querySelector('.acredit').getBoundingClientRect().height") < 30
    page.keyboard.press(
        "Tab"
    )  # the keyboard reaches the credit, opens it, and leaving closes the list
    page.keyboard.press("Enter")
    assert page.evaluate("document.querySelector('.acredit').open")
    assert page.evaluate(LIST)["legend"]  # the credit is over the legend, not under it
    credit, panel, area, rows_high = page.evaluate(
        """() => { const r = s => document.querySelector(s).getBoundingClientRect();
        return [r('.acredit').bottom, r('.apanel').bottom, r('#map').bottom,
          r('.alist').height]; }"""
    )
    assert credit <= panel <= area and rows_high >= 100
    said = page.inner_text(".acredit")
    assert "Contains information licensed under the Open Government Licence – Canada" in said
    assert "CPCAD, Environment and Climate Change Canada" in said
    bc = open_map(browser, urls[7085][0])
    count(bc, N)
    assert rows(bc, "a")
    assert bc.locator(".acredit").count() == 0 and "Open Government" not in bc.inner_text("body")
    # the map's own credit, always in view, does not name the parks on either site
    assert "attribution" not in (ASSETS / "map_area.js").read_text()
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    assert page.evaluate("document.querySelector('.apanel').hidden")
    assert page.errors == bc.errors == []


@pytest.mark.parametrize("place", [6712, 7085])
def test_on_a_phone_the_whole_open_list_is_on_the_screen_with_nothing_over_it(
    browser, sites, place
):
    page = open_map(browser, sites[1][place][0])
    count(page, N)
    page.set_viewport_size({"width": 390, "height": 640})
    page.add_style_tag(content=MAPLIBRE)
    page.evaluate(CORNER)
    if page.locator(".area.acol").count():
        page.locator(".area .atoggle").click()
    assert rows(page, "a")
    got = page.evaluate(LIST)
    assert got["top"] > 0 and got["bottom"] <= got["screen"] and got["over"] == []
    assert got["legend"]
    page.eval_on_selector(".alist", "e => { e.scrollTop = e.scrollHeight; }")
    assert page.evaluate(LIST)["last"] <= got["bottom"] and page.errors == []
