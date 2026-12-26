"""Explore as the home page in Chromium: the real map beside a stand-in Identify page, over the
stand-ins for MapLibre and deck.gl that test_map_groups_browser.py uses, so it runs offline. Beside
Identify the map's dots take the Identify levels' colours."""

import functools
import gzip
import http.server
import threading

import numpy as np
import pytest

from what_to_id import site_files, split_page
from what_to_id.map_points import encode_points
from what_to_id.page_identify import LEVELS
from what_to_id.page_map import render_map

from . import test_embeddings_browser as eb
from . import test_map_groups_browser as mg
from .embeddings_fixture import TREE, pool_frame

browser = eb.browser
N = 300
# the overlay keeps its layers, so a test can read the dots' colours
STUB = mg.STUB.replace(
    "MapboxOverlay: class { setProps() {} }",
    "MapboxOverlay: class { setProps(p) { window.__layers = p.layers; } }",
)
IDENTIFY = '<!doctype html><title>Identify</title><p id="status">300 to identify</p>'
GREEN, GREY = [0, 158, 115, 170], [150, 150, 150, 60]  # level 1 and no level, as in level_colour.js


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("explore-home")
    pool = pool_frame(range(1, N + 1))
    pool["iconic_taxon"] = [g for g, n in mg.SIZES.items() for _ in range(n)]
    blobs, meta = encode_points(pool, TREE)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / "map.html").write_text(render_map(meta, freeze=None))
    # record i at level i % 6: none, the four levels, and 5 before the page names it
    levels = gzip.compress((np.arange(N) % 6).astype("u1").tobytes())
    site_files.publish(root, "levels", "pool-levels.bin", levels)
    (root / "identify.html").write_text(IDENTIFY)
    (root / "embeddings.html").write_text("<!doctype html><title>Photo space</title>")
    split_page.build(root)
    served = []

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            served.append(self.path)

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Quiet, directory=str(root))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", served
    server.shutdown()


def open_page(browser, url, width=1280, colour=None):
    p = browser.new_page(viewport={"width": width, "height": 900})
    if colour:  # a viewer who chose a colouring before (the default is groups)
        p.add_init_script(f"localStorage.setItem('wtid-colour-by', '{colour}')")
    p.errors = []
    p.on("pageerror", lambda e: p.errors.append(str(e)))
    p.route(
        "https://unpkg.com/**",
        lambda r: r.fulfill(
            body=STUB if r.request.url.endswith(".js") else "", content_type="text/javascript"
        ),
    )
    p.route("https://api.inaturalist.org/**", lambda r: r.fulfill(json={"results": []}))
    p.goto(url)
    return p


def map_frame(page):
    page.wait_for_function(
        "document.getElementById('map')?.contentDocument?.getElementById('count')?.textContent"
        ".startsWith('300 ')"
    )
    return next(f for f in page.frames if "map.html" in f.url)


# the fill colours of records 0, 1 and 5, and whether the legend has its Levels | Groups switch
COLOURS = """() => { const c = window.__layers[0].props.data.attributes.getFillColor.value,
  at = i => Array.from(c.slice(4 * i, 4 * i + 4)), l = document.querySelector('.lvleg');
  return {c0: at(0), c1: at(1), c2: at(2), c5: at(5),
    legend: !!l && !l.hidden && !l.querySelector('.seg').hidden,
    names: l ? [...l.querySelectorAll('.lr')].map(s => s.textContent) : []}; }"""


def test_beside_identify_the_dots_take_the_level_colours_and_go_back_without_it(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html", colour="levels")
    frame = map_frame(page)
    frame.wait_for_function(f"({COLOURS})().legend")
    got = frame.evaluate(COLOURS)
    assert got["c0"] == GREY and got["c1"] == GREEN  # no level is faint grey, still drawn
    assert got["c5"] not in (GREY, GREEN) and got["c5"][3] > GREY[3]  # level 5 has its own colour
    assert got["names"] == [name for _, name, _ in LEVELS] + ["No level"]
    assert got["c2"] == got["c5"]  # a close call takes its tab's colour, Might be wrong's
    page.click("[data-p=identify]", modifiers=["Shift"])  # the map alone: the group colours again
    frame.wait_for_function(f"!({COLOURS})().legend")
    got = frame.evaluate(COLOURS)
    assert got["c1"][3] == 110 and got["c1"] != GREEN
    page.click("[data-p=identify]", modifiers=["Shift"])
    frame.wait_for_function(f"({COLOURS})().legend")
    assert page.errors == []
    page.close()


def test_the_legend_toggles_between_level_and_group_colours_and_picks_levels(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    frame = map_frame(page)
    frame.wait_for_function(f"({COLOURS})().legend")
    page.click("#sbl")  # the legend is in the state bar's Legend sheet
    assert frame.get_attribute(".lvleg .seg button:last-child", "aria-pressed") == "true"  # Groups
    frame.click(".lvleg .seg button:first-child")  # Levels
    frame.wait_for_function(f"({COLOURS})().c1[3] === 170")
    frame.click(".lvleg .seg button:last-child")  # Groups
    frame.wait_for_function(f"({COLOURS})().c1[3] === 110")
    got = frame.evaluate(COLOURS)
    assert got["legend"] and got["names"] == [] and got["c1"] != GREEN  # the rows go
    assert frame.locator(".lvleg .lrows span").count() == len(mg.SIZES)  # one swatch a group
    frame.click(".lvleg .seg button:first-child")  # Levels
    frame.wait_for_function(f"({COLOURS})().c1[3] === 170")
    assert frame.evaluate(COLOURS)["c1"] == GREEN
    rows = frame.locator(".lvleg .lr")
    rows.nth(0).click()  # pick level 1: only its dots stay, as a filter chip picks
    frame.wait_for_function(f"({COLOURS})().c5[3] === 0")
    got = frame.evaluate(COLOURS)
    assert got["c1"] == GREEN and got["c0"][3] == 0
    assert rows.nth(0).get_attribute("aria-pressed") == "true"
    assert rows.nth(1).get_attribute("aria-pressed") == "false"
    rows.last.click()  # and No level: two picks show both
    frame.wait_for_function(f"({COLOURS})().c0[3] > 0")
    assert frame.evaluate(COLOURS)["c5"][3] == 0
    rows.nth(0).click()
    rows.last.click()  # nothing picked: every level shows again
    frame.wait_for_function(f"({COLOURS})().c5[3] > 0")
    assert frame.evaluate(COLOURS)["c1"] == GREEN
    assert page.errors == []
    page.close()


def test_the_standalone_map_keeps_the_group_colours_and_never_loads_the_levels(browser, site):
    base, served = site
    served.clear()
    page = open_page(browser, f"{base}/map.html?standalone=1")
    page.wait_for_function("document.getElementById('count').textContent.startsWith('300 ')")
    got = page.evaluate(COLOURS)
    assert got["c1"][3] == 110 and not got["legend"]
    assert not any("pool-levels" in s for s in served)
    assert page.errors == []
    page.close()


def test_the_header_keeps_one_line_at_1280(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    map_frame(page)
    tops = page.evaluate(
        "[...document.querySelectorAll('.site-brand, .hm, #xbar > *:not([hidden]):not(.note)')]"
        ".filter(e => e.offsetWidth).map(e => { const r = e.getBoundingClientRect();"
        " return Math.round(r.top + r.height / 2); })"
    )
    assert max(tops) - min(tops) <= 2, tops
    assert page.evaluate("document.documentElement.scrollWidth") <= 1280
    page.close()


BLOCK = """Object.defineProperty(window, 'localStorage', {configurable: true,
  get() { throw new DOMException('blocked', 'SecurityError'); }});"""


def test_remembered_groups_apply_to_a_link_without_groups_and_show_all_clears_them(browser, site):
    base = site[0]
    page = open_page(browser, f"{base}/map.html?standalone=1")
    page.wait_for_function("document.getElementById('count').textContent.startsWith('300 ')")
    assert page.is_hidden("#gkeep") and page.is_hidden("#mine")  # nothing picked, nothing kept
    page.locator("#groups > li").nth(2).locator(".gb").click()
    page.click("#gkeep")
    assert page.evaluate("localStorage.getItem('wtid-my-groups')") == "Aves"
    assert page.text_content("#gkeep") == "Forget these groups"
    page.goto("about:blank")  # a new load, not a hash change
    page.goto(f"{base}/map.html?standalone=1#at=5/49/-123")  # a link that names no groups
    page.wait_for_function("document.getElementById('count').textContent.startsWith('30 ')")
    assert page.is_visible("#mine") and page.text_content("#mine").startswith("Your groups")
    page.click("#mine button")  # Show all
    page.wait_for_function("document.getElementById('count').textContent.startsWith('300 ')")
    assert page.is_hidden("#mine")
    page.goto("about:blank")
    page.goto(f"{base}/map.html?standalone=1#groups=Insecta")  # a link's own groups win
    page.wait_for_function("document.getElementById('count').textContent.startsWith('100 ')")
    assert page.is_hidden("#mine")
    assert page.errors == []
    page.close()
    # Explore hands them to every pane, so Identify and the map agree
    page = open_page(browser, f"{base}/explore.html")
    page.evaluate("localStorage.setItem('wtid-my-groups', 'Aves')")
    page.goto(f"{base}/explore.html")
    page.wait_for_function(
        "document.getElementById('map')?.contentDocument?.getElementById('count')?.textContent"
        ".startsWith('30 ')"
    )
    assert next(f for f in page.frames if "map.html" in f.url).is_visible("#mine")
    assert "groups=Aves" in next(f for f in page.frames if "identify.html" in f.url).url
    page.evaluate("localStorage.removeItem('wtid-my-groups')")
    assert page.errors == []
    page.close()


def test_with_storage_blocked_the_map_and_explore_still_work(browser, site):
    page = open_page(browser, "about:blank")
    page.add_init_script(BLOCK)
    page.goto(f"{site[0]}/map.html?standalone=1")
    page.wait_for_function("document.getElementById('count').textContent.startsWith('300 ')")
    page.locator("#groups > li").nth(2).locator(".gb").click()
    page.wait_for_function("document.getElementById('count').textContent.startsWith('30 ')")
    assert page.is_hidden("#gkeep")  # nothing can be kept, so nothing is offered
    page.goto(f"{site[0]}/explore.html")
    map_frame(page)
    assert page.errors == []
    page.close()


def test_the_bar_follows_the_language_and_names_the_panes_still_in_english(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    assert page.evaluate("document.documentElement.lang") == "en"
    assert page.locator("#frnote").is_hidden()
    page.close()
    page = open_page(browser, f"{site[0]}/explore.html?lang=fr#groups=Aves")
    assert page.evaluate("document.documentElement.lang") == "fr"
    page.wait_for_function(
        "/^\\d+ à identifier · \\d+ sur la carte$/"
        ".test(document.getElementById('counts').textContent)"
    )
    panes = page.eval_on_selector_all(".seg button", "e => e.map(x => x.firstChild.textContent)")
    assert panes == ["Carte", "Identifier", "Espace photo"]
    assert page.evaluate("I18N.tr('Taxonomy')") == "Taxonomie"  # this site has no tree
    assert page.locator(".seg").first.get_attribute("aria-label") == "Vue"
    assert page.get_by_role("button", name="Filtres · 1").is_visible()  # and no second "Filters"
    assert page.locator("#frnote").is_hidden()
    page.click(".seg [data-p=space]")
    assert page.inner_text("#frnote") == "Le volet Espace photo est encore en anglais."
    with page.expect_navigation():
        page.click(".lng a[lang=en]")
    page.wait_for_function("document.documentElement.lang === 'en'")
    assert page.locator("#frnote").is_hidden()
    assert "groups=Aves" in page.url and page.errors == []
    page.close()


@pytest.mark.parametrize("width", [320, 375, 700, 960, 1100, 1280])
@pytest.mark.parametrize("lang", ["en", "fr"])
def test_the_header_holds_the_language_links_at_every_width(browser, site, lang, width):
    page = open_page(browser, f"{site[0]}/explore.html?lang={lang}", width=width)
    page.wait_for_function("/\\d/.test(document.getElementById('counts').textContent)")
    assert page.evaluate("document.documentElement.scrollWidth") == width
    other = {"en": "fr", "fr": "en"}[lang]
    assert page.locator(f".lng a[lang={other}]").is_visible()
    page.close()


def test_the_header_count_keeps_a_french_number_whole(browser, site):
    page = open_page(browser, f"{site[0]}/explore.html")
    map_frame(page)
    # French groups thousands with a narrow no-break space; English with a comma
    for text, want in (
        ("9\u202f702\u202f802 à identifier", "9\u202f702\u202f802 to identify"),
        ("9,702,802 to identify", "9,702,802 to identify"),
        ("300 to identify · 2 in a survey gap", "300 to identify"),
        ("Loading…", "… to identify"),
    ):
        page.evaluate(
            "t => { document.getElementById('identify').contentDocument"
            ".getElementById('status').textContent = t; }",
            text,
        )
        page.wait_for_function(  # the header redraws its counts on a timer
            "w => document.getElementById('counts').textContent.startsWith(w)", arg=want
        )
    assert page.errors == []
    page.close()
