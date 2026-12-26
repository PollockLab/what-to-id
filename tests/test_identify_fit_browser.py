"""Level 3's range filter without the look-alike file: pool-levels-fit.bin holds, per level-3
record, what fits() answers, so the default tab never downloads pool-levels-looks.bin.
iNaturalist is stubbed."""

import gzip
import json
import re
import urllib.request

import numpy as np
import pandas as pd
import pytest

from what_to_id import pool_levels, site_files

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame

browser = eb.browser
N = ib.N


def write_ranges(root, pts):
    """A big triangle first (it takes the cells it overlaps), then 0.1 degree squares over most of
    the pool; level 3's suggestions are Bombus b and Apis c, holding other halves."""
    d = root / "ranges"
    d.mkdir()
    sq = [(x, y) for x in np.arange(-123.6, -122.85, 0.1) for y in np.arange(48.4, 49.25, 0.1)]
    ring = [np.float32([[-123.6, 48.4], [-123.0, 48.4], [-123.6, 49.0]])]
    ring += [np.float32([[x, y], [x + 0.1, y], [x + 0.1, y + 0.1], [x, y + 0.1]]) for x, y in sq]
    rng = np.random.default_rng(5)

    def pick(first):  # cell 0 is the triangle: in one range, not the other
        return [0] * first + (1 + np.flatnonzero(rng.random(len(ring) - 1) < 0.5)).tolist()

    pd.DataFrame(
        {"name": ["Bombus a", "Bombus b", "Apis c"], "cells": [pick(0), pick(1), pick(0)]}
    ).to_parquet(d / "level-ranges.parquet")
    pd.DataFrame({"lat": [r[:, 1] for r in ring], "lon": [r[:, 0] for r in ring]}).to_parquet(
        d / "level-range-cells.parquet"
    )
    pd.DataFrame(
        {
            "id": pts["id"].to_numpy(np.int64),
            "range_note": pd.Series([None] * len(pts), dtype=object),
            "lat": pts["lat"].astype("float32"),
            "lon": pts["lon"].astype("float32"),
            "out_km": pd.array(np.arange(len(pts)) * 37 % 120, dtype="Int32"),
        }
    ).to_parquet(d / "range-notes.parquet")
    return d


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    pytest.importorskip("pyarrow")
    ids = np.random.default_rng(1).choice(2**32 - 2, N, replace=False) + 1
    score = np.random.default_rng(2).normal(size=N).astype("float32")
    root = tmp_path_factory.mktemp("identify-fit-site")
    server, pts = ib.serve(root, pool_frame(ids), score, ranges=write_ranges)
    yield f"http://127.0.0.1:{server.server_port}", pts, root
    server.shutdown()


def fetch(base, name):
    with urllib.request.urlopen(f"{base}/{name}") as r:
        return r.read()


def files(base):
    return site_files.read_meta(fetch(base, site_files.MAP_NAME).decode())["files"]


def fit_ids(base, pts):
    """The ids of the level-3 records the fit file marks as fitting, and all level-3 ids."""
    f = files(base)
    level, _ = pool_levels.unpack(fetch(base, f["levels"]))
    bits = np.unpackbits(
        np.frombuffer(gzip.decompress(fetch(base, f["fit"])), np.uint8), bitorder="little"
    )
    ids = pts["id"].to_numpy()[level == 3]
    return set(ids[bits[: len(ids)] == 1].tolist()), set(ids.tolist())


def settled(page):
    page.wait_for_function("__identify.ranges()")
    page.wait_for_load_state("networkidle")


def test_the_fit_bits_are_what_the_page_answers_with_the_look_alikes_loaded(browser, site):
    base, pts, _ = site
    fit, level3 = fit_ids(base, pts)
    assert 0 < len(fit) < len(level3)  # both answers occur
    for out, want in (("-1", fit), ("1", level3 - fit)):
        page = ib.open_identify(browser, base, f"#lvl=3&conf=all&run=1&out={out}")
        settled(page)
        assert set(page.evaluate("__identify.view()")[3]) == want
        page.close()


def test_the_default_tab_reads_no_look_alikes_and_counts_level_3_as_the_level_3_page_does(
    browser, site
):
    base, _, _ = site
    f = files(base)
    page = browser.new_page()
    eb.stub_inat(page, None)
    asked = []
    page.on("request", lambda r: asked.append(r.url))
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_function(eb.POOL)
    settled(page)
    assert [u for u in asked if f["fit"] in u] and not [u for u in asked if f["looks"] in u]
    count = page.locator('#tabs [data-lv="3"] b').inner_text()
    total = page.evaluate("__identify.total()[3]")
    page.locator('#tabs [data-lv="3"]').click()
    page.wait_for_function(
        f"performance.getEntriesByType('resource').some(e => e.name.includes('{f['looks']}'))"
    )
    page.wait_for_load_state("networkidle")
    assert page.locator('#tabs [data-lv="3"] b').inner_text() == count
    assert page.evaluate("__identify.total()[3]") == total
    direct = ib.open_identify(browser, base, "#lvl=3")
    settled(direct)
    assert direct.evaluate("__identify.total()[3]") == total


def test_a_map_without_the_fit_file_or_with_it_failing_reads_the_look_alikes_as_before(
    browser, site
):
    base, _, _ = site
    f = files(base)
    page = ib.open_identify(browser, base, "#lvl=3")
    settled(page)
    total = page.evaluate("__identify.total()[3]")
    page.close()
    meta = json.loads(fetch(base, "map-meta.json"))
    del meta["files"]["fit"]
    for fail in (False, True):
        page = browser.new_page()
        eb.stub_inat(page, None)
        asked = []
        page.on("request", lambda r, a=asked: a.append(r.url))
        if fail:
            page.route(f"**/{f['fit']}*", lambda r: r.abort())
        else:
            page.route("**/map-meta.json*", lambda r: r.fulfill(json=meta))
        page.goto(f"{base}/identify.html#lvl=1")
        page.wait_for_function(eb.POOL)
        settled(page)
        page.wait_for_function(
            f"performance.getEntriesByType('resource').some(e => e.name.includes('{f['looks']}'))"
        )
        assert page.evaluate("__identify.total()[3]") == total
        assert [u for u in asked if f["looks"] in u]
        page.close()


# a level tab's exact count (its title) and what follows it
TAB = "lv => { const t = document.querySelector(`#tabs [data-lv='${lv}']`);"
TAB += " return [t.children[1].title, t.lastChild.textContent]; }"


def test_the_level_counts_of_the_first_list_are_the_loaded_ones_and_never_move(browser, site):
    base, _, _ = site
    f = files(base)
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    pool, ranges = [], []
    page.route(eb.POOL_FILE, lambda r: pool.append(r))
    page.route(f"**/{f['range']}*", lambda r: ranges.append(r))
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_selector("#grid .card")
    early = [page.evaluate(TAB, lv) for lv in (1, 3)]
    assert early[1][0] and early[1][1] == " · best 5%"  # the cut is named with the first number
    eb.land(page, pool)  # the records, with the range file still on its way
    page.wait_for_timeout(500)
    assert ranges and not page.evaluate("__identify.ranges()")
    assert [page.evaluate(TAB, lv) for lv in (1, 3)] == early
    for r in ranges:
        r.continue_()
    settled(page)
    total = page.evaluate("__identify.total()")
    assert [page.evaluate(TAB, lv) for lv in (1, 3)] == early
    assert [int(e[0].replace(",", "")) for e in early] == [total[1], total[3]]
    level, _ = pool_levels.unpack(fetch(base, f["levels"]))
    assert 0 < total[3] < (level == 3).sum() // 20  # the Best 5% and the range both cut


CARDS = "[count, cap].flatMap(e => e.textContent.match(/^[\\d,]+|\\([\\d,]+ records/g) || [])"


def test_the_first_card_count_of_level_3_is_the_loaded_one(browser, site):
    base, _, _ = site
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    pool = []
    page.route(eb.POOL_FILE, lambda r: pool.append(r))
    page.goto(f"{base}/identify.html#lvl=3")
    page.wait_for_selector("#grid .card")
    early = page.evaluate(CARDS)  # the heading's cards, then the caption's cards and records
    assert len(early) == 3 and early[0] == early[1]
    eb.land(page, pool)
    settled(page)
    assert page.evaluate(CARDS) == early


def test_a_first_list_under_another_best_share_shows_no_level_3_count_until_it_is_known(
    browser, site
):
    base, _, _ = site
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{base}/identify.html#lvl=3&conf=20")
    page.wait_for_selector("#grid .card")
    assert page.evaluate(TAB, 3) == ["", ""] and page.evaluate(TAB, 1)[0]
    assert page.evaluate(CARDS) == []  # nor a card count: the first list's is the Best 5%'s
    eb.land(page, held)
    settled(page)
    assert page.evaluate(TAB, 3) == [f"{page.evaluate('__identify.total()[3]'):,}", " · best 20%"]


def test_a_filter_picked_while_the_range_file_is_out_is_counted_at_once(browser, site):
    base, _, _ = site
    f = files(base)
    page = browser.new_page()
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    pool = []
    page.route(eb.POOL_FILE, lambda r: pool.append(r))
    page.route(f"**/{f['range']}*", lambda r: None)  # never answered
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_selector("#grid .card")
    eb.land(page, pool)
    page.wait_for_timeout(500)
    before = page.evaluate(TAB, 1)[0]
    page.evaluate("location.hash = 'lvl=1&groups=Aves'")
    page.wait_for_function(f"t => ({TAB})(1)[0] !== t", arg=before)
    assert page.evaluate(TAB, 1)[0] == f"{page.evaluate('__identify.total()[1]'):,}"
    page.close()


# every distinct caption and count line the page shows, from its first paint
CAPS = """window.__caps={cap:[],count:[]};new MutationObserver(()=>{for(const k in __caps){
const c=document.getElementById(k),t=c&&c.textContent,a=__caps[k];if(t&&t!==a[a.length-1])a.push(t)}
}).observe(document,{subtree:true,childList:true,characterData:true})"""


def no_dip(page):
    """Every count shown on the way lies between the first and the settled one."""
    for seen in page.evaluate("Object.values(__caps)"):
        n = [int(m[0].replace(",", "")) for m in (re.match(r"[\d,]+", t) for t in seen) if m]
        assert len(n) > 1 and sorted({min(n), max(n)}) == sorted({n[0], n[-1]}), seen


def late_load(browser, base, hash_, late):
    """The page once its records are in, the `late` files answered only after they would have
    been drawn alone."""
    held = []
    page = ib.open_identify(browser, base, hash_, init=CAPS)
    files = re.compile(rf"/pool-levels-({late})[\w-]*\.")
    page.route(files, lambda r: held.append(r))
    page.evaluate("caches.delete('wtid-data')")
    page.reload()
    page.wait_for_selector("#grid .card")
    page.evaluate("document.dispatchEvent(new Event('wtid-pool'))")  # the records are asked for
    page.wait_for_timeout(1500)  # they land, and a list drawn from them alone would show
    assert held, "the late files were never asked for"
    page.unroute(files)  # one asked for from here on is answered at once
    for r in held:
        r.continue_()
    page.wait_for_function(eb.POOL)
    settled(page)
    page.wait_for_timeout(1500)
    return page


FILTERED = ["#lvl=3&sort=conf", "#lvl=3&groups=Aves"]  # the fixture shows these two dip


@pytest.mark.parametrize("hash_", ["#lvl=3", *FILTERED])
@pytest.mark.parametrize("late", ["fit", "range", "fit|range"])
def test_the_count_never_dips_while_the_records_load(browser, site, hash_, late):
    """Level 3's count reads its fits and ranges: the records alone would list other cards, so
    the first cards and their count stay until both are in, under a filter too."""
    page = late_load(browser, site[0], hash_, late)
    no_dip(page)
    first, *rest = page.evaluate("__caps.cap")
    if hash_ == "#lvl=3":
        assert len(rest) == 1  # the first cards' caption, then the settled one
        assert first.split(";")[0] == "4 cards to ID (4 records"
        assert rest[0].startswith("4 cards to ID (4 records, ") and rest[0].endswith(
            first.split(";")[1]
        )
    assert page.errors == []
    page.close()


@pytest.fixture(scope="module")
def narrow(tmp_path_factory):
    """A site whose records are all at level 3: its best 5% holds more than 3 of a species."""
    ids = np.random.default_rng(1).choice(2**32 - 2, N, replace=False) + 1
    score = np.random.default_rng(2).normal(size=N).astype("float32")
    root = tmp_path_factory.mktemp("identify-narrow-site")
    server, _ = ib.serve(root, pool_frame(ids), score, ranges=write_ranges, levels=np.full(N, 3))
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_the_count_waits_for_the_suggestions_its_cards_per_species_read(browser, narrow):
    """3 cards per suggested species: records without their suggestions are cut by their own
    label instead, 21 cards here, so the first cards stay until the suggestions are in."""
    page = late_load(browser, narrow, "#lvl=3", "looks")
    n = [int(t.split()[0]) for t in page.evaluate("__caps.cap")]
    assert set(n) == {9}, n  # 3 suggested species
    assert page.errors == []
    page.close()


FAIL = {
    "hang": lambda r: None,
    "404": lambda r: r.fulfill(status=404),
    "abort": lambda r: r.abort(),
    "short": lambda r: r.fulfill(body=b"xx"),
}


@pytest.mark.parametrize("how", FAIL)
@pytest.mark.parametrize("late", ["fit", "range", "looks"])
def test_a_late_file_that_fails_or_never_answers_holds_nothing_up(browser, site, late, how):
    """The wait for level 3's late files is bounded: the records, the filters and the other tabs
    never depend on them."""
    page = ib.open_identify(browser, site[0], "#lvl=3")
    page.route(re.compile(rf"/pool-levels-{late}\."), FAIL[how])
    page.evaluate("caches.delete('wtid-data')")
    page.reload()
    page.wait_for_selector("#grid .card")
    page.wait_for_function(eb.POOL, timeout=10000)
    page.wait_for_function("/ in a level/.test(document.getElementById('status').textContent)")
    assert page.locator("#sortb:disabled, #bwhat:disabled, #bwhen:disabled").count() == 0
    page.evaluate("location.hash = 'lvl=3&groups=Aves'")
    page.wait_for_function("__identify.view()[3].length && !!document.querySelector('#grid .card')")
    page.evaluate("location.hash = 'lvl=1'")
    page.wait_for_function(f"({TAB})(1)[0] && document.querySelector('#tabs [aria-selected=true]')")
    assert page.locator("#grid .card").count()
    page.close()
