"""The map's record card in Chromium: its closest matches (thumbnails and numbered dots), its range
chip, and the Identify pane opening it. MapLibre and deck.gl come from the CDN, so this runs with
-m network. The basemap is blank and iNaturalist is stubbed."""

import functools
import http.server
import re
import threading
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from what_to_id import split_page
from what_to_id.map_points import encode_points
from what_to_id.page_map import render_map

from . import test_embeddings_browser as eb
from . import test_identify_ranges_browser as rb
from .atlas_index_fixture import write_fixture
from .embeddings_fixture import TREE, pool_frame
from .test_atlas_search_browser import PNG, RangeHandler

pytestmark = pytest.mark.network
browser = eb.browser
BLANK = '{"version":8,"sources":{},"layers":[]}'
# a basemap that credits OpenStreetMap and CARTO as the live one does
CREDITED = {
    "version": 8,
    "sources": {
        "s": {
            "type": "geojson",
            "data": {"type": "FeatureCollection", "features": []},
            "attribution": '<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            ' <a href="https://carto.com/attributions">CARTO</a>',
        }
    },
    "layers": [{"id": "c", "type": "circle", "source": "s"}],
}
# the layers the map last gave deck.gl, to read the numbered dots (deck loads after the page starts)
HOOK = """(() => { const t = setInterval(() => { const O = window.deck && deck.MapboxOverlay;
  if (!O) return; clearInterval(t); const f = O.prototype.setProps;
  O.prototype.setProps = function (p) { if (p && p.layers) window.__layers = p.layers;
    return f.call(this, p); }; }, 1); })()"""


def serve(root, handler=RangeHandler):
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(handler, directory=str(root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture(scope="module")
def atlas_site(tmp_path_factory):
    """A map whose card reads the closest matches of the faiss fixture's index."""
    pytest.importorskip("faiss")
    root = tmp_path_factory.mktemp("map-card-atlas")
    ref = write_fixture(root / "atlas")
    ids = np.random.default_rng(1).choice(2**32 - 2, eb.TOTAL, replace=False) + 1  # as the fixture
    in_pool = set(ids[: eb.POOL_N].tolist())
    blobs, meta = encode_points(pool_frame(ids[: eb.POOL_N]), TREE)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / "map.html").write_text(render_map(meta, freeze=None, data_url="atlas/"))
    source = next(x for x in ref["lookups"] if x["id"] in in_pool and x["neighbors"])
    server = serve(root)
    yield f"http://127.0.0.1:{server.server_port}", source["id"], source["neighbors"][0], in_pool
    server.shutdown()


@pytest.fixture(scope="module")
def range_site(tmp_path_factory):
    """The Identify range fixture's ten records, with the map, Identify and Explore pages."""
    root = tmp_path_factory.mktemp("map-card-ranges")
    rb.write_site(root)
    split_page.build(root)
    server = serve(root, rb.ib.Quiet)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def stub(page):
    """Every observation needs an ID and has a photo; the basemap is blank."""

    def inat(route):
        url = urlparse(route.request.url)
        ids = parse_qs(url.query).get("id", [url.path.rsplit("/", 1)[1]])[0].split(",")
        results = [
            {
                "id": int(i),
                "quality_grade": "needs_id",
                "observed_on": "2026-05-01",
                "place_guess": "Vancouver, BC",
                "photos": [{"url": f"https://static.inaturalist.org/photos/{i}/square.jpg"}],
                "taxon": {"name": f"Taxon {i}", "preferred_common_name": f"Common {i}"},
            }
            for i in ids
        ]
        route.fulfill(json={"results": results}, headers={"access-control-allow-origin": "*"})

    page.route(re.compile(r"https://api\.inaturalist\.org/v1/observations.*"), inat)
    page.route(
        "https://static.inaturalist.org/**", lambda r: r.fulfill(body=PNG, content_type="image/png")
    )
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(body=BLANK))


def open_map(browser, url, width=1280):
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub(page)
    page.add_init_script(HOOK)
    page.goto(url)
    return page


def layer(page, name):
    return page.evaluate(
        "n => { const l = (window.__layers || []).find(x => x.id === n);"
        " return l && l.props.data.length; }",
        name,
    )


def card_id(page):
    return int(page.locator("#card a.btn").get_attribute("href").rsplit("/", 1)[1])


def test_the_card_lists_its_closest_matches_and_a_click_opens_that_record(browser, atlas_site):
    base, mine, want, in_pool = atlas_site
    page = open_map(browser, f"{base}/map.html?standalone=1#record={mine}&at=9/49/-123")
    page.wait_for_selector("#nbrs button")
    assert card_id(page) == mine
    buttons = page.locator("#nbrs button")
    assert [int(b.get_attribute("data-id")) for b in buttons.all()] == want
    assert page.locator("#nbrs .rank").all_inner_texts() == [str(k + 1) for k in range(len(want))]
    link = page.locator("#nbrs a", has_text="More like this")
    assert link.get_attribute("href") == f"search.html#id={mine}"
    on_map = [i for i in want if i in in_pool]
    assert on_map and layer(page, "nbr") == len(on_map) and layer(page, "nbr-rank") == len(on_map)
    target = on_map[0]
    page.locator(f"#nbrs button[data-id='{target}']").click()
    page.wait_for_function(f"document.querySelector('#card a.btn').href.endsWith('/{target}')")
    page.wait_for_function(f"location.hash.includes('record={target}')")
    page.wait_for_selector("#nbrs button")
    assert page.locator("#card").is_visible() and layer(page, "sel") is not None
    page.keyboard.press("Escape")
    assert page.locator("#card").is_hidden() and layer(page, "nbr") is None
    assert not any(w in page.inner_text("body").lower() for w in rb.FORBIDDEN)
    assert page.errors == []
    page.close()


def test_a_card_without_neighbour_data_hides_the_section(browser, atlas_site, range_site):
    base, mine, *_ = atlas_site
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub(page)
    page.route("**/atlas/manifest.json", lambda r: r.fulfill(status=404))
    page.goto(f"{base}/map.html?standalone=1#record={mine}&at=9/49/-123")
    page.wait_for_selector("#card .ph img")
    page.wait_for_timeout(500)
    assert page.locator("#nbrs").is_hidden() and page.locator("#nbrs button").count() == 0
    page.close()
    page = open_map(browser, f"{range_site}/map.html?standalone=1#record=3000&at=9/49/-123")
    page.wait_for_selector("#card .ph img")  # a map built without an index has no matches either
    assert page.locator("#nbrs").is_hidden()
    assert page.errors == []
    page.close()


def test_the_card_has_a_range_chip_that_opens_the_map_on_hover_and_closes_on_escape(
    browser, range_site
):
    page = open_map(browser, f"{range_site}/map.html?standalone=1#record=3000&at=9/49/-123")
    chip = page.locator("#card .rchip")
    chip.wait_for()
    assert chip.inner_text() == "About 1,200 km outside" and "bad" in chip.get_attribute("class")
    pop = page.locator("#rpop")
    chip.hover()
    pop.wait_for(state="visible")
    assert pop.locator("canvas").get_attribute("aria-label") == (
        "Range map: this record is outside the range of Taxon 2. "
        "About 1,200 km outside the label's usual range."
    )
    assert pop.locator(".rleg").inner_text().split("\n") == ["Taxon 2", "this record"]
    page.keyboard.press("Escape")
    assert pop.is_hidden() and page.locator("#card").is_visible()  # the first Escape is the map's
    page.keyboard.press("Escape")
    assert page.locator("#card").is_hidden()
    page.locator("#rpop").evaluate("e => e.remove()")
    assert page.errors == []
    page.close()


def test_the_chip_moves_with_the_card_and_is_absent_without_the_range_file(browser, range_site):
    page = open_map(browser, f"{range_site}/map.html?standalone=1#record=1000&at=9/49/-123")
    page.locator("#card .rchip").wait_for()
    assert page.locator("#card .rchip").inner_text() == "In range"
    page.locator("#card .rchip").hover()
    page.locator("#rpop").wait_for(state="visible")
    page.evaluate("document.querySelector('#card .x').click()")
    page.locator("#rpop").wait_for(state="hidden")  # the popover goes with its card
    page.close()
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub(page)
    page.route("**/pool-levels-range.*", lambda r: r.fulfill(status=404))
    with page.expect_response(lambda r: "pool-levels-range" in r.url):
        page.goto(f"{range_site}/map.html?standalone=1#record=3000&at=9/49/-123")
    page.wait_for_selector("#card .ph img")
    page.wait_for_timeout(300)
    assert page.locator("#card").is_visible() and page.locator(".rchip").count() == 0
    assert page.errors == []
    page.close()


def test_an_identify_card_click_opens_the_map_card_but_hover_does_not(browser, range_site):
    page = open_map(browser, f"{range_site}/explore.html")
    page.wait_for_function(
        "() => { const d = document.getElementById('identify')?.contentDocument;"
        " return d && d.querySelectorAll('#grid .card').length > 0; }",
        timeout=60000,
    )
    ident = next(f for f in page.frames if f.url.split("?")[0].endswith("/identify.html"))
    left = next(f for f in page.frames if f.url.split("?")[0].endswith("/map.html"))
    left.wait_for_function("/records$|of 10/.test(document.getElementById('count').textContent)")
    card = ident.locator("#grid .card").first
    want = int(card.get_attribute("data-id"))
    card.hover()
    page.wait_for_timeout(400)
    assert left.locator("#card").is_hidden()
    card.locator(".title").click()
    left.locator("#card").wait_for(state="visible")
    assert int(left.locator("#card a.btn").get_attribute("href").rsplit("/", 1)[1]) == want
    assert page.errors == []
    page.close()


def strip_box(page):
    return page.locator("#card").bounding_box()


def test_minimize_keeps_the_selection_docks_top_right_and_survives_picks(browser, atlas_site):
    base, mine, want, in_pool = atlas_site
    page = open_map(browser, f"{base}/map.html?standalone=1#record={mine}&at=9/49/-123")
    page.wait_for_selector("#nbrs button")
    btn = page.locator("#card .mn")
    assert btn.get_attribute("aria-expanded") == "true"
    assert btn.get_attribute("aria-label") == "Minimize card"
    nbr = layer(page, "nbr")
    btn.click()
    assert btn.get_attribute("aria-expanded") == "false"
    assert btn.get_attribute("aria-label") == "Show card"
    assert page.locator("#card.min").count() == 1
    box = strip_box(page)
    mp = page.locator("#map").bounding_box()
    assert 44 <= box["height"] <= 52
    zoom = page.locator(".maplibregl-ctrl-top-right").bounding_box()
    assert abs(box["x"] + box["width"] - (zoom["x"] - 8)) < 2  # left of the zoom buttons
    assert box["x"] + box["width"] > mp["x"] + mp["width"] - 120
    assert abs(box["y"] - (mp["y"] + 8)) < 2
    assert layer(page, "sel") == 1 and layer(page, "nbr") == nbr
    assert page.locator("#card h2").is_visible() and page.locator("#card a.btn").is_hidden()
    page.mouse.move(600, 500)
    page.mouse.down()
    page.mouse.move(400, 400, steps=5)
    page.mouse.up()
    assert strip_box(page) == box
    target = next(i for i in want if i in in_pool)
    page.evaluate(  # the strip hides the thumbnails: stand in for a pick off the card
        "t => { const b = document.querySelector(`#nbrs button[data-id='${t}']`);"
        " b.addEventListener('click', e => e.stopPropagation()); b.click(); }",
        target,
    )
    page.wait_for_function(f"document.querySelector('#card a.btn').href.endsWith('/{target}')")
    assert page.locator("#card.min").count() == 1 and layer(page, "sel") == 1
    page.locator("#card .mn").click()
    assert page.locator("#card.min").count() == 0 and page.locator("#card a.btn").is_visible()
    page.locator("#card .mn").click()
    page.locator("#card h2").click()  # anywhere on the strip restores
    assert page.locator("#card.min").count() == 0
    page.locator("#card .mn").click()
    page.locator("#card .x:not(.sh)").click()
    assert page.locator("#card").is_hidden() and layer(page, "sel") is None
    assert layer(page, "nbr") is None
    assert page.locator("#card.min").count() == 0  # the next pick opens the full card
    assert page.locator("#card .mn").get_attribute("aria-expanded") == "true"
    assert not any(w in page.inner_text("body").lower() for w in rb.FORBIDDEN)
    assert page.errors == []
    page.close()


def test_escape_clears_a_minimized_card_and_a_phone_strip_sits_at_the_bottom(browser, range_site):
    page = open_map(browser, f"{range_site}/map.html?standalone=1#record=3000&at=9/49/-123", 400)
    page.locator("#card .rchip").wait_for()
    page.locator("#card .mn").click()
    box = strip_box(page)
    assert 44 <= box["height"] <= 52 and abs(box["y"] + box["height"] - (900 - 8)) < 2
    assert page.locator("#card .rchip").is_visible()
    page.locator("#card h2").click()  # a tap toggles
    assert page.locator("#card.min").count() == 0
    page.locator("#card .mn").click()
    page.mouse.move(200, 300)  # off the chip, whose hover opens the range popover
    page.keyboard.press("Escape")
    assert page.locator("#card").is_hidden() and layer(page, "sel") is None
    assert page.errors == []
    page.close()


def test_an_identify_click_opens_the_full_card_over_a_minimized_one(browser, range_site):
    page = open_map(browser, f"{range_site}/explore.html")
    page.wait_for_function(
        "() => { const d = document.getElementById('identify')?.contentDocument;"
        " return d && d.querySelectorAll('#grid .card').length > 0; }",
        timeout=60000,
    )
    ident = next(f for f in page.frames if f.url.split("?")[0].endswith("/identify.html"))
    left = next(f for f in page.frames if f.url.split("?")[0].endswith("/map.html"))
    left.wait_for_function("/records$|of 10/.test(document.getElementById('count').textContent)")
    ident.locator("#grid .card .title").first.click()
    left.locator("#card").wait_for(state="visible")
    left.locator("#card .mn").click()
    assert left.locator("#card.min").count() == 1
    ident.locator("#cpx").click()  # the compare panel the first click opened covers the grid
    ident.locator("#grid .card .title").nth(1).click()
    left.wait_for_function("!document.getElementById('card').classList.contains('min')")
    assert left.locator("#card a.btn").is_visible()
    assert page.errors == []
    page.close()


def test_the_card_saves_records_and_opens_them_in_identify(browser, range_site):
    page = open_map(browser, f"{range_site}/map.html?standalone=1#record=1000&at=9/49/-123")
    card = page.locator("#card")
    save = card.locator(".sv button[aria-pressed]")
    save.wait_for()
    assert save.get_attribute("aria-pressed") == "false"
    assert card.get_by_role("link", name=re.compile(r"Saved \(")).is_hidden()
    save.click()
    assert save.get_attribute("aria-pressed") == "true" and "Saved" in save.inner_text()
    page.evaluate(
        "SavedRecords.toggle(3000)"
    )  # another record saved elsewhere, e.g. the other frame
    link = card.get_by_role("link", name="Saved (2)")
    ids = parse_qs(urlparse(link.get_attribute("href")).query)["id"][0].split(",")
    assert sorted(ids) == ["1000", "3000"]
    page.goto(f"{range_site}/map.html?standalone=1#record=2000&at=9/49/-123")  # a card reopened
    page.reload()
    save.wait_for()
    assert save.get_attribute("aria-pressed") == "false"
    page.goto(f"{range_site}/map.html?standalone=1#record=1000&at=9/49/-123")
    page.reload()
    save.wait_for()
    assert save.get_attribute("aria-pressed") == "true"
    card.get_by_role("button", name="Clear saved").click()
    assert page.evaluate("SavedRecords.ids()") == []
    assert save.get_attribute("aria-pressed") == "false"
    assert card.get_by_role("link", name=re.compile(r"Saved \(")).is_hidden()
    assert page.errors == []
    page.close()


def test_on_a_short_phone_help_identify_stays_in_reach_under_the_photo(browser, range_site):
    page = open_map(browser, f"{range_site}/map.html?standalone=1#record=3000&at=9/49/-123", 400)
    page.set_viewport_size({"width": 400, "height": 560})
    page.locator("#card .rchip").wait_for()
    reach = (
        "(() => { const c = document.getElementById('card'), b = c.querySelector('.btn'),"
        " r = b.getBoundingClientRect();"
        " return [c.scrollHeight > c.clientHeight, r.bottom <= c.getBoundingClientRect().bottom,"
        " document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === b]; })()"
    )
    assert page.evaluate(reach) == [True, True, True]
    assert page.errors == []
    page.close()


@pytest.mark.parametrize(
    "lang,said",
    [
        (
            "en",
            "Could not load the records. "
            "Check your connection, or reload the page in a few minutes.",
        ),
        (
            "fr",
            "Impossible de charger les observations. "
            "Vérifiez votre connexion ou rechargez la page dans quelques minutes.",
        ),
    ],
)
def test_a_blocked_pool_keeps_its_error_in_the_count(browser, range_site, lang, said):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    stub(page)
    page.route("**/pool*.bin", lambda r: r.abort())
    page.goto(f"{range_site}/map.html?standalone=1&lang={lang}")
    page.wait_for_function("t => document.getElementById('count').textContent === t", arg=said)
    page.locator(
        "#months button"
    ).first.click()  # a filter change renders again, which must not say "Loading"
    page.wait_for_timeout(500)
    assert page.locator("#count").inner_text() == said
    page.close()


def test_the_map_sits_in_the_main_landmark_the_skip_link_targets(browser, range_site):
    page = open_map(browser, f"{range_site}/map.html?standalone=1")
    assert page.locator("main#main-content > #map[role=application]").count() == 1
    assert page.get_attribute(".site-skip", "href") == "#main-content"
    page.wait_for_selector("#map canvas")
    box = page.locator("#map").bounding_box()
    assert box["width"] > 600 and box["height"] > 300  # the inner map still fills the page
    page.close()


def test_touch_gets_tap_wording_and_the_slider_and_credits_are_24px_targets(browser, range_site):
    page = open_map(browser, f"{range_site}/map.html?standalone=1")
    page.unroute("https://basemaps.cartocdn.com/**")
    page.route("https://basemaps.cartocdn.com/**", lambda r: r.fulfill(json=CREDITED))
    page.reload()
    page.wait_for_selector(".maplibregl-ctrl-attrib a")
    assert page.locator(".onhover").is_visible() and page.locator(".ontouch").is_hidden()
    assert page.evaluate("getComputedStyle(document.getElementById('accr')).minHeight") == "24px"
    sizes = page.evaluate(
        "[...document.querySelectorAll('.maplibregl-ctrl-attrib a')]"
        ".map(e => e.getBoundingClientRect().height)"
    )
    assert len(sizes) >= 2 and min(sizes) >= 24  # the OSM and CARTO credits
    page.close()
    ctx = browser.new_context(
        viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True
    )
    page = ctx.new_page()
    stub(page)
    page.goto(f"{range_site}/map.html?standalone=1")
    assert page.locator(".ontouch").is_visible() and page.locator(".onhover").is_hidden()
    ctx.close()
