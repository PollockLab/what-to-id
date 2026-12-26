"""The Identify pane of the split page in Chromium: open by default beside the map, first on a
phone, and following the map's group chips, area and lasso and the photo search. The map is a
photo space here (the real one needs a CDN), as in the other split tests."""

import re

import numpy as np
import pandas as pd
import pytest

from what_to_id import pool_levels, split_page
from what_to_id.identify import IDENTIFY_COLUMNS
from what_to_id.map_points import decode_points, encode_points
from what_to_id.page_identify import build as build_identify

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import TREE, pool_frame
from .test_embeddings_browser import POOL_N, TOTAL, stub_inat

browser, site = eb.browser, eb.site


@pytest.fixture(scope="module")
def pts(site, tmp_path_factory):
    """The photo-space site gains an Identify page over its pool; the pool's points come back."""
    # the newest embeddings-site dir is the one `site` just made for this module
    root = max(
        tmp_path_factory.getbasetemp().glob("embeddings-site*"), key=lambda p: p.stat().st_mtime
    )
    ids = np.random.default_rng(1).choice(2**32 - 2, TOTAL, replace=False) + 1
    blobs, meta = encode_points(pool_frame(ids[:POOL_N]), TREE)
    pts = decode_points(blobs, meta)
    pd.DataFrame(
        {
            "id": pts["id"].to_numpy(np.int64),
            "taxon_id": pts["taxon_id"].to_numpy(np.int64),
            "level": (1 + np.arange(POOL_N) % 4).astype("int8"),
            "score": np.random.default_rng(2).normal(size=POOL_N).astype("float32"),
            "score2": np.float32(0),
            "looks_like": pd.Series(["Bombus a"] * POOL_N, dtype="category"),
        }
    )[list(IDENTIFY_COLUMNS)].to_parquet(root / "identify.parquet")
    pool_levels.build(root, parquet=root / "identify.parquet")
    build_identify(root)
    split_page.build(root, map_url="embeddings.html")  # offers Identify now it exists
    return pts


def test_the_split_page_offers_identify_only_once_it_is_built(tmp_path):
    html = split_page.build(tmp_path).read_text()
    assert 'data-p="identify"' not in html and "identify:null" in html
    assert "['identify','map']" in html  # the default only applies when FILES keeps identify
    (tmp_path / "identify.html").write_text("")
    html = split_page.build(tmp_path).read_text()
    assert 'data-p="identify"' in html and 'identify:"identify.html"' in html


def test_the_split_page_offers_the_photo_space_only_once_it_is_built(tmp_path):
    shown = (split_page.SPACE_BUTTON, *split_page.SPACE_NOTES)
    html = split_page.build(tmp_path).read_text()
    page = re.sub(r"(?s)<script>.*?</script>", "", html)  # the French word list keeps every variant
    assert "space:null" in html and not [x for x in shown if x in page]
    (tmp_path / "embeddings.html").write_text("")
    html = split_page.build(tmp_path).read_text()
    assert 'space:"embeddings.html"' in html and all(x in html for x in shown)


def test_the_national_explore_says_canada_and_labels_the_bc_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(split_page, "PLACE_ID", 6712)
    monkeypatch.setenv("ROOT_IS_CANADA", "true")
    html = split_page.build(tmp_path).read_text()
    assert "\xa0· Canada</span>" in html and "· BC<" not in html
    assert '<a href="bc/predation.html"' in html and "Predation</a>" in html
    assert '<a href="terms.html"' in html and '<a href="leaderboard.html"' in html


def explore(browser, base, query="", width=1280, hold=None):
    page = browser.new_page(viewport={"width": width, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())  # no live checklist: the card order stays put
    page.held = []
    if hold:
        page.route(hold, lambda r: page.held.append(r))  # kept waiting until the test lets them go
    page.goto(f"{base}/explore.html{query}")
    return page


def frame_of(page, name):
    page.wait_for_function(
        f"document.getElementById('{name}')?.contentDocument?.readyState === 'complete'"
    )
    return next(f for f in page.frames if f.url.split("?")[0].endswith(f"/{name_file[name]}"))


name_file = {"identify": "identify.html", "map": "embeddings.html"}


def ids(frame):
    frame.wait_for_function(eb.POOL)
    return sorted(frame.evaluate("__identify.ids()"))


def test_the_default_view_is_identify_beside_the_map_and_the_switch_lists_four_panes(
    browser, site, pts
):
    page = explore(browser, site[0])
    frame_of(page, "identify")
    frame_of(page, "map")
    shown = page.evaluate("[...document.querySelectorAll('iframe')].map(f => f.id)")
    assert shown == ["map", "identify"]  # the map first, its filter rail leftmost
    assert page.locator("#xbar .seg button").all_inner_texts() == [
        "Map",
        "Identify",
        "Photo space",
        "Taxonomy",
    ]
    assert page.locator("[data-p=identify]").get_attribute("aria-pressed") == "true"
    assert page.locator("[data-p=space]").get_attribute("aria-pressed") == "false"
    page.wait_for_function("/to identify/.test(document.getElementById('counts').textContent)")
    assert page.errors == []
    page.close()


def test_old_views_still_open_their_panes_and_each_pane_toggles(browser, site, pts):
    page = explore(browser, site[0], "?view=map-space")
    frame_of(page, "map")
    assert page.evaluate("[...document.querySelectorAll('iframe')].map(f => f.id)") == [
        "map",
        "space",
    ]
    page.click("[data-p=identify]", modifiers=["Shift"])
    frame_of(page, "identify")
    assert page.evaluate("[...document.querySelectorAll('iframe')].map(f => f.id)") == [
        "map",
        "identify",
        "space",
    ]
    page.click("[data-p=identify]", modifiers=["Shift"])
    page.wait_for_function("document.getElementById('identify').hidden")
    assert page.errors == []
    page.close()


def test_a_group_picked_on_the_map_narrows_identify_to_the_map_filters_ids(browser, site, pts):
    page = explore(browser, site[0])
    ident = frame_of(page, "identify")
    assert len(ids(ident)) == POOL_N
    page.frame_locator("#map").locator("#gbar").click()  # groups start folded
    page.frame_locator("#map").locator("#groups button[data-g='0']").click()  # Aves
    ident.wait_for_function(f"__identify.ids().length < {POOL_N}")
    assert ids(ident) == sorted(pts["id"][pts["iconic_taxon"] == "Aves"].tolist())
    assert "groups=Aves" in page.evaluate("location.hash")
    assert page.errors == []
    page.close()


def test_the_hash_selection_reaches_identify_on_load(browser, site, pts):
    page = explore(browser, site[0], "#groups=Aves")
    ident = frame_of(page, "identify")
    assert ids(ident) == sorted(pts["id"][pts["iconic_taxon"] == "Aves"].tolist())
    page.close()


def test_the_maps_area_and_a_lasso_reach_identify(browser, site, pts):
    page = explore(browser, site[0])
    ident, left = frame_of(page, "identify"), frame_of(page, "map")
    ident.wait_for_function(eb.POOL)  # an area posted earlier is lost
    west = float(np.median(pts["lon"]))
    inside = pts["lon"] > west
    ring = [west, 48, -122, 48, -122, 50, west, 50]
    area = left.evaluate("r => MapArea.encode([r])", ring)
    left.evaluate("a => parent.postMessage({type: 'wtid-area', area: a}, location.origin)", area)
    ident.wait_for_function(f"__identify.ids().length < {POOL_N}")
    assert ids(ident) == sorted(pts["id"][inside].tolist())
    lasso = sorted(pts["id"][inside].tolist())[::3]
    left.evaluate(
        "l => parent.postMessage({type: 'wtid-keep', ids: new Uint32Array(l)}, location.origin)",
        lasso,
    )
    ident.wait_for_function(f"__identify.ids().length === {len(lasso)}")
    assert ids(ident) == lasso
    left.evaluate("parent.postMessage({type: 'wtid-keep', ids: null}, location.origin)")
    ident.wait_for_function(f"__identify.ids().length === {int(inside.sum())}")
    assert page.errors == []
    page.close()


def test_the_photo_search_subset_reaches_identify_and_clears_with_its_chip(browser, site, pts):
    page = explore(browser, site[0])
    ident = frame_of(page, "identify")
    assert len(ids(ident)) == POOL_N
    page.fill("#sq", f"https://www.inaturalist.org/observations/{int(pts['id'].iloc[0])}")
    page.press("#sq", "Enter")
    ident.wait_for_function(f"__identify.ids().length < {POOL_N}")
    chip = page.frame_locator("#map").locator("#selbar li:has-text('Photo search')")
    chip.wait_for(state="attached")
    n = int(
        page.frame_locator("#map").locator("#count").inner_text().split(" ")[0].replace(",", "")
    )
    assert len(ids(ident)) == n
    chip.locator("button").click()
    ident.wait_for_function(f"__identify.ids().length === {POOL_N}")
    assert page.errors == []
    page.close()


def test_a_phone_shows_identify_first(browser, site, pts):
    page = explore(browser, site[0], width=390)
    frame_of(page, "identify")
    assert page.evaluate("[...document.querySelectorAll('iframe')].map(f => f.id)") == ["identify"]
    page.click("[data-p=map]")  # a toggle picks the pane on a phone
    frame_of(page, "map")
    assert page.evaluate("[...document.querySelectorAll('iframe')].map(f => f.id)") == ["map"]
    assert page.errors == []
    page.close()


def test_the_old_levels_page_forwards_its_group_to_identify_and_the_map(browser, site, pts):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    stub_inat(page, None)
    page.goto(f"{site[0]}/levels.html#level=weird&g=Aves&out=1")
    page.wait_for_url("**/explore.html**")
    assert page.evaluate("new URLSearchParams(location.search).get('view')") == "identify-map"
    assert page.evaluate("location.hash") == "#groups=Aves"
    assert ids(frame_of(page, "identify")) == sorted(
        pts["id"][pts["iconic_taxon"] == "Aves"].tolist()
    )
    page.close()


def test_the_levels_forward_is_written_beside_explore(tmp_path):
    split_page.build(tmp_path)
    html = (tmp_path / "levels.html").read_text()
    assert "explore.html?view=identify-map" in html and "groups=" in html


def test_a_record_picked_before_the_records_land_is_ringed_once_they_have(browser, site, pts):
    page = explore(browser, site[0], hold=re.compile(r"-levels\.\w+\.bin"))
    ident, left = frame_of(page, "identify"), frame_of(page, "map")
    ident.wait_for_selector("#grid .card")
    assert page.held and ident.evaluate("!window.__identify")  # the preview: no records yet
    a = ident.evaluate("+document.querySelector('#grid .card').dataset.id")
    left.evaluate(f"parent.postMessage({{type: 'wtid-record', id: {a}}}, location.origin)")
    page.wait_for_function(f"location.hash.includes('id={a}')")  # relayed to the pane
    for r in page.held:
        r.continue_()
    ident.wait_for_function(eb.POOL)
    ident.wait_for_function(f"document.querySelector('.card.cur')?.dataset.id === '{a}'")
    lv = ident.evaluate("document.querySelector('#tabs [aria-selected=true]').dataset.lv")
    ident.click("#tabs [data-lv]:not([aria-selected=true])")
    ident.click(f"#tabs [data-lv='{lv}']")  # the grid is drawn again with new cards
    ident.wait_for_function(f"document.querySelector('.card.cur')?.dataset.id === '{a}'")
    page.close()


def test_a_record_picked_while_its_card_is_not_drawn_is_ringed_once_it_is(browser, site):
    page = explore(browser, site[0])
    ident, left = frame_of(page, "identify"), frame_of(page, "map")
    ident.wait_for_function(eb.POOL)
    ident.wait_for_selector("#grid .card")
    here = ident.evaluate("document.querySelector('#tabs [aria-selected=true]').dataset.lv")
    a = ident.evaluate("document.querySelector('#grid .card').dataset.id")
    ident.click("#tabs [data-lv]:not([aria-selected=true])")
    ident.wait_for_selector(f'.card[data-id="{a}"]', state="detached")
    left.evaluate(f"parent.postMessage({{type: 'wtid-record', id: {a}}}, location.origin)")
    page.wait_for_function(f"location.hash.includes('id={a}')")  # relayed to the pane
    ident.click(f"#tabs [data-lv='{here}']")
    ident.wait_for_function(f"document.querySelector('.card.cur')?.dataset.id === '{a}'")
    page.close()


def test_a_pick_further_down_the_level_takes_the_ring_from_the_card_before(browser, site):
    page = explore(browser, site[0])
    ident, left = frame_of(page, "identify"), frame_of(page, "map")
    ident.wait_for_function(eb.POOL)
    drawn = "[...document.querySelectorAll('#grid .card')].map(c => c.dataset.id)"
    ringed = "[...document.querySelectorAll('.card.cur')].map(c => c.dataset.id).join()"
    ident.wait_for_selector("#more:not([hidden])", state="attached")
    here = ident.evaluate(drawn)
    lv = ident.evaluate("+document.querySelector('#tabs [aria-selected=true]').dataset.lv")
    later = next(str(i) for i in ident.evaluate(f"__identify.view()[{lv}]") if str(i) not in here)
    pick = "parent.postMessage({type: 'wtid-record', id: %s}, location.origin)"
    left.evaluate(pick % here[0])
    ident.wait_for_function(f"{ringed} === '{here[0]}'")
    left.evaluate(pick % later)
    ident.wait_for_function(f"{ringed} === ''")
    ident.evaluate("document.querySelector('#more').click()")
    ident.wait_for_function(f"{ringed} === '{later}'")
    page.close()


SPY = (
    "window.__m = []; "
    "addEventListener('message', e => e.data && __m.push([e.data.type, e.data.id]))"
)


def first_cards(ident, n=3):
    ident.wait_for_function(eb.POOL)  # the preview's cards may be replaced
    ident.wait_for_function(f"document.querySelectorAll('#grid .card').length >= {n}")
    return [
        int(i)
        for i in ident.evaluate(
            "[...document.querySelectorAll('#grid .card')].map(c => c.dataset.id)"
        )
    ][:n]


def test_the_compare_panels_next_card_is_told_to_the_other_panes(browser, site, pts):
    page = explore(browser, site[0])
    ident, left = frame_of(page, "identify"), frame_of(page, "map")
    a, b, _ = first_cards(ident)
    left.evaluate(SPY)
    ident.locator(f"#grid .card[data-id='{a}']").click(position={"x": 20, "y": 60})
    ident.wait_for_function("!document.getElementById('cpanel').hidden")
    left.evaluate("__m.length = 0")
    ident.evaluate("document.getElementById('cpj').click()")
    left.wait_for_function(f"__m.some(m => m[0] === 'wtid-record' && m[1] === {b})")
    ident.evaluate("document.getElementById('cpk').click()")
    left.wait_for_function(f"__m.some(m => m[0] === 'wtid-record' && m[1] === {a})")
    assert page.errors == []
    page.close()


def test_a_record_picked_in_another_pane_rings_its_card_and_moves_the_open_panel(
    browser, site, pts
):
    page = explore(browser, site[0])
    ident, left = frame_of(page, "identify"), frame_of(page, "map")
    a, b, c = first_cards(ident)
    left.evaluate(f"parent.postMessage({{type: 'wtid-record', id: {b}}}, location.origin)")
    ident.wait_for_function(f"document.querySelector('.card.cur')?.dataset.id === '{b}'")
    assert ident.evaluate(
        "document.getElementById('cpanel')?.hidden ?? true"
    )  # no panel forced open
    ident.locator(f"#grid .card[data-id='{a}']").click(position={"x": 20, "y": 60})
    ident.wait_for_function("!document.getElementById('cpanel').hidden")
    left.evaluate(f"parent.postMessage({{type: 'wtid-record', id: {c}}}, location.origin)")
    ident.wait_for_function(f"document.querySelector('.card.cur')?.dataset.id === '{c}'")
    assert ident.evaluate("document.getElementById('cpat').textContent").startswith("3 of")
    left.evaluate("parent.postMessage({type: 'wtid-record', id: 1}, location.origin)")  # not drawn
    assert ident.evaluate("document.querySelector('.card.cur').dataset.id") == str(c)
    assert page.errors == []
    page.close()


def test_what_opens_the_photo_space_full_screen_and_show_cards_returns_with_the_filters(
    browser, site, pts
):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    stub_inat(page, None)
    page.goto(f"{site[0]}/identify.html#lvl=2&conf=all")
    page.click("#bwhat")
    page.wait_for_selector("#xlinks:not([hidden])")
    page.click("#xspace")
    page.wait_for_url("**/explore.html?view=space*")
    assert "lvl=2" in page.evaluate("location.hash")  # the filters travel in the address
    assert page.get_attribute("#xback", "href").startswith("identify.html")
    page.click("#xback")
    page.wait_for_url("**/identify.html*")
    assert page.evaluate("location.hash") == "#lvl=2&conf=all"  # back to the same address
    page.click("#bwhat")
    page.click("#xtree")
    page.wait_for_url("**/explore.html?view=tree*")
    page.keyboard.press("Escape")  # Esc leaves too
    page.wait_for_url("**/identify.html*")
    assert page.evaluate("location.hash") == "#lvl=2&conf=all"
    page.close()


def test_a_click_toggles_a_pane_beside_the_others_and_the_last_one_stays(browser, site, pts):
    page = explore(browser, site[0])
    frame_of(page, "identify")
    frame_of(page, "map")

    def shown():
        return page.evaluate(
            "[...document.querySelectorAll('iframe:not(.rail)')]"
            ".filter(f => !f.hidden).map(f => f.id)"
        )

    def pressed(n):
        return page.locator(f"[data-p={n}]").get_attribute("aria-pressed")

    assert page.locator("#sbs").count() == 0  # no Side by side button any more
    assert sorted(shown()) == ["identify", "map"]
    assert pressed("identify") == "true" and pressed("map") == "true"
    page.click("[data-p=map]")  # a plain click turns the map off, Identify stays
    page.wait_for_function("document.getElementById('map').classList.contains('rail')")
    assert shown() == ["identify"] and pressed("map") == "false"
    page.click("[data-p=identify]")  # the last pane cannot be turned off
    assert shown() == ["identify"] and pressed("identify") == "true"
    page.click("[data-p=map]")  # a plain click turns it back on beside Identify
    page.wait_for_function("!document.getElementById('map').classList.contains('rail')")
    assert sorted(shown()) == ["identify", "map"] and pressed("map") == "true"
    assert page.evaluate("localStorage.getItem('wtid-multi')") is None
    assert page.errors == []
    page.close()
