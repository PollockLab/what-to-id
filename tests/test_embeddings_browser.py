"""Photo-space page in Chromium: layout parts and the map's shards on a Range-capable server.

The iNaturalist API is stubbed and deck.gl is replaced by a recorder (the CDN build needs WebGL).
"""

import functools
import gzip
import hashlib
import http.server
import json
import os
import re
import threading
from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from what_to_id import site_files, tree_page
from what_to_id.embeddings_page import build
from what_to_id.map_points import encode_points
from what_to_id.page_map import render_map
from what_to_id.split_page import build as build_split

from .atlas_index_fixture import FIXTURE_DELTA, FIXTURE_ROWS, write_fixture
from .embeddings_fixture import BBOX, GROUPS, TREE, pool_frame, write_layout
from .test_atlas_search_browser import PNG, SITE_ROOT, RangeHandler

TOTAL = FIXTURE_ROWS + FIXTURE_DELTA
POOL_N = 2100  # the pool lacks the last 100 indexed observations, as if they had left Needs ID
BIG = np.random.default_rng(2).bytes(8 * 2**20 + 3)  # a layout-sized file, an odd tail byte

# Identify's records in, asked for first: the page leaves them until something needs them
POOL = "(window.__identify||(document.dispatchEvent(new Event('wtid-pool')),0))"
# the files that hold them: the listed records, or every record in shards
POOL_FILE = re.compile(r"/pool-(\d+|rows)\.\w+\.bin")


def land(page, held):
    """Ask for the records and let the requests `held` caught through until they are in."""
    for _ in range(300):
        while held:
            held.pop().continue_()
        if page.evaluate(POOL):
            return
        page.wait_for_timeout(100)
    raise AssertionError("the records never landed")


DECK_STUB = """
window.deck = {
  Deck: class { constructor(p) { this.props = p; window.__deck = this; }
    setProps(p) { Object.assign(this.props, p); }
    getViewports() { return [{ unproject: (p) => p }]; } },
  OrthographicView: class { constructor(p) { this.props = p; } },
  ScatterplotLayer: class { constructor(p) { this.props = p; this.id = p.id; } },
  PathLayer: class { constructor(p) { this.props = p; this.id = p.id; } },
  BitmapLayer: class { constructor(p) { this.props = p; this.id = p.id; } },
  TextLayer: class { constructor(p) { this.props = p; this.id = p.id; } },
  DataFilterExtension: class { initializeState() {} },
};"""


def no_results(route):
    route.fulfill(json={"results": []}, headers={"access-control-allow-origin": "*"})


@pytest.fixture(scope="module")
def browser(request):
    required = os.environ.get("WHAT_TO_ID_REQUIRE_BROWSER") == "1"
    api = __import__("playwright.sync_api").sync_api if required else None
    if not required:
        api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as pw:
        try:
            # no test reaches a real server: iNaturalist answers with nothing unless a test stubs it
            hosts = ("127.0.0.1", "localhost", "gc.zgo.at")  # the last serves the counting script
            if request.node.get_closest_marker("network"):
                hosts += ("unpkg.com",)  # the map's real libraries
            rules = ", ".join(["MAP * ~NOTFOUND", *(f"EXCLUDE {h}" for h in hosts)])
            instance = pw.chromium.launch(args=[f"--host-rules={rules}"])
        except Exception as error:
            if required:
                pytest.fail(f"Required Chromium unavailable: {error}")
            pytest.skip(f"Chromium unavailable: {error}")
        new_page = instance.new_page

        def stubbed(**options):
            page = new_page(**options)
            page.route("https://api.inaturalist.org/**", no_results)
            return page

        instance.new_page = stubbed
        yield instance
        instance.close()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    pytest.importorskip("faiss")
    root = tmp_path_factory.mktemp("embeddings-site")
    atlas = root / "atlas"
    ref = write_fixture(atlas)
    ids = np.random.default_rng(1).choice(2**32 - 2, TOTAL, replace=False) + 1  # as the fixture
    rng = np.random.default_rng(5)
    xy = np.column_stack(
        [rng.uniform(BBOX[0], BBOX[2], TOTAL), rng.uniform(BBOX[1], BBOX[3], TOTAL)]
    )
    manifest = json.loads((atlas / "manifest.json").read_text())
    layout = write_layout(
        atlas,
        {
            "layout-base-20261025": (ids[:FIXTURE_ROWS], xy[:FIXTURE_ROWS]),
            "layout-delta-20260101-0000": (ids[FIXTURE_ROWS:], xy[FIXTURE_ROWS:]),
        },
        manifest,
    )
    # even rows have no other ID, so one agreeing ID makes them Research Grade; odd rows have one
    # ID that disagrees
    pool = pool_frame(ids[:POOL_N]).assign(ident_count=np.arange(POOL_N) % 2, agree=0)
    blobs, meta = encode_points(pool, TREE)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / "map.html").write_text(render_map(meta, freeze=None))
    # the map of life's look-alike file, every record unknown (its contract: two planes of n bytes)
    look = gzip.compress(b"\xff" * POOL_N + b"\x0f" * POOL_N)
    site_files.publish(root, "lookalike", "pool-lookalike.bin", look)
    (atlas / "big.bin").write_bytes(BIG)
    build(root, data_url="atlas/")
    # the map needs MapLibre from a CDN, so the split page here holds two photo spaces
    tree_page.build(root)
    build_split(root, map_url="embeddings.html")
    handler = functools.partial(RangeHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    SITE_ROOT[f"http://127.0.0.1:{server.server_port}"] = root
    yield f"http://127.0.0.1:{server.server_port}", ref, set(ids[:POOL_N].tolist()), layout
    server.shutdown()


def stub_inat(page, drop):
    """Every observation needs an ID with a photo, except `drop`, which is Research Grade."""
    calls = []

    def observations(route):
        ids = [int(i) for i in parse_qs(urlparse(route.request.url).query)["id"][0].split(",")]
        calls.append(ids)
        results = [
            {
                "id": i,
                "quality_grade": "research" if i == drop else "needs_id",
                "observed_on": "2026-05-01",
                "place_guess": "Vancouver, BC",
                "photos": [{"url": f"https://static.inaturalist.org/photos/{i}/square.jpg"}],
                "taxon": {"name": f"Taxon {i}", "preferred_common_name": f"Common {i}"},
            }
            for i in ids
        ]
        route.fulfill(json={"results": results}, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/observations*", observations)
    page.route(
        "https://static.inaturalist.org/**", lambda r: r.fulfill(body=PNG, content_type="image/png")
    )
    page.route(
        "https://unpkg.com/**", lambda r: r.fulfill(body=DECK_STUB, content_type="text/javascript")
    )
    return calls


@pytest.fixture
def open_page(browser, site):
    base, ref, _, _ = site
    pages = []

    def opener(hash_="", drop=None, width=1280, query="standalone=1"):
        page = browser.new_page(viewport={"width": width, "height": 900})
        pages.append(page)
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
        page.on("requestfailed", lambda r: page.errors.append(f"failed {r.url}"))
        page.calls = stub_inat(page, drop)
        page.goto(f"{base}/embeddings.html?{query}{hash_}")
        return page

    yield opener
    for page in pages:
        page.close()


def layer(page, name):
    return page.evaluate(
        "n => { const l = __deck.props.layers.find(x => x.id === n);"
        " return l && {n: l.props.data.length, cats: l.props.filterCategories}; }",
        name,
    )


def ready(page):
    page.wait_for_function("window.__deck && __deck.props.layers.length > 0")
    page.wait_for_function("document.getElementById('status').textContent === ''")  # shards joined


def test_points_are_the_join_of_layout_and_pool(open_page):
    page = open_page()
    ready(page)
    assert layer(page, "pts")["n"] == POOL_N  # layout holds 2150, the pool 2100: the join is 2100
    assert page.locator("#count").inner_text() == f"{POOL_N:,} shown of {POOL_N:,}"
    assert page.locator("#groups button[data-g]").count() == len(GROUPS)
    info, honest = page.locator("#hinfo"), page.locator("#honest")
    assert not honest.is_visible() and info.get_attribute("aria-expanded") == "false"
    info.click()
    assert honest.is_visible() and info.get_attribute("aria-expanded") == "true"
    text = honest.inner_text()
    assert "Measured on the layout" in text and "50%" in text and "12" in text
    assert "not identification confidence" in text and "lossy" in text
    assert "sample" not in page.locator("#intro").inner_text()
    page.keyboard.press("Escape")
    assert not honest.is_visible() and info.get_attribute("aria-expanded") == "false"
    assert page.errors == []


@pytest.mark.parametrize(
    "place,says",
    [(7085, "are not placed yet"), (6712, "are not in the photo index, which starts in 2025")],
)
def test_the_count_says_why_records_are_missing_and_a_second_view_reuses_the_pool_files(
    browser, site, place, says
):
    base, *_ = site
    html = (SITE_ROOT[base] / "map.html").read_text()
    meta = json.loads(html.split("var META=", 1)[1].split(";var BASEMAPS=", 1)[0])
    meta.update(place_id=place, n=POOL_N + 100)
    context = browser.new_context()
    asked = []  # what reaches the network: routing turns the HTTP cache off

    def count(route):
        asked.append(route.request.url)
        route.continue_()

    context.route(POOL_FILE, count)
    context.route("**/map-meta.json", lambda r: r.fulfill(json=meta))
    for _ in range(2):
        page = context.new_page()
        stub_inat(page, None)
        page.goto(f"{base}/embeddings.html?standalone=1")
        ready(page)
        more = page.locator("#more").text_content()
        assert more == f"(100 of the map’s {POOL_N + 100:,} records {says})"
    assert asked and len(asked) == len(set(asked))
    context.close()


def test_a_layout_sized_file_arrives_in_parallel_ranges_or_whole_from_a_server_without_them(
    open_page,
):
    page = open_page()
    ready(page)
    ranges = {"big.bin": [], "plain.bin": []}
    page.on(
        "request",
        lambda r: (
            ranges[r.url.rsplit("/", 1)[1]].append(r.headers.get("range"))
            if r.url.rsplit("/", 1)[1] in ranges
            else None
        ),
    )
    page.route("**/atlas/plain.bin", lambda r: r.fulfill(body=BIG, status=200))  # ignores Range
    got = page.evaluate(
        """async (names) => {
      const idx = await AtlasSearchIndex.open(new URL('atlas/', location.href).href), out = [];
      for (const name of names) {
        const buf = await idx.parallel(name), h = await crypto.subtle.digest('SHA-256', buf);
        const hex = Array.from(new Uint8Array(h), b => b.toString(16).padStart(2, '0')).join('');
        out.push([buf.byteLength, hex]);
      }
      return out; }""",
        ["big.bin", "plain.bin"],
    )
    want = [len(BIG), hashlib.sha256(BIG).hexdigest()]
    assert got == [want, want]
    assert len([r for r in ranges["big.bin"] if r]) > 2, ranges  # a probe and parallel reads
    assert ranges["plain.bin"] == ["bytes=0-0"]  # a 200 answer is the whole file: no more reads
    assert page.errors == []


def test_group_chip_steps_pick_leave_out_clear_and_all_groups_resets(open_page):
    page = open_page()
    ready(page)
    each = POOL_N // 3
    count = page.locator("#count")
    chip = page.locator("#groups button[data-g='0']")  # Aves
    chip.click()  # picked: only Aves
    assert count.inner_text() == f"{each:,} shown of {POOL_N:,}"
    assert layer(page, "pts")["cats"][0] == [0]
    assert (
        chip.get_attribute("aria-pressed") == "true"
        and page.evaluate("location.hash") == "#groups=Aves"
    )
    chip.click()  # left out: the other two
    assert count.inner_text() == f"{POOL_N - each:,} shown of {POOL_N:,}"
    assert layer(page, "pts")["cats"][0] == [1, 2]
    assert "not " in chip.inner_text() and page.evaluate("location.hash") == "#groups=-Aves"
    chip.click()  # cleared
    assert (
        count.inner_text() == f"{POOL_N:,} shown of {POOL_N:,}"
        and page.evaluate("location.hash") == ""
    )
    chip.click()
    page.get_by_role("button", name="All groups").click()
    assert count.inner_text() == f"{POOL_N:,} shown of {POOL_N:,}"
    assert layer(page, "pts")["cats"][0] == [0, 1, 2]
    assert page.evaluate("location.hash") == ""
    assert page.errors == []


def test_groups_fold_into_a_share_bar_open_when_standalone_and_folded_when_embedded(open_page):
    wide = open_page()
    ready(wide)
    assert wide.locator("#gdet").evaluate("d => d.open")  # standalone and wide
    embedded = open_page(query="embed=1&standalone=1")
    ready(embedded)
    assert not embedded.locator("#gdet").evaluate("d => d.open")
    assert not embedded.locator("#groups button[data-g='0']").is_visible()
    segs = embedded.locator("#gbar i")
    assert segs.count() == 3  # one per group with points
    widths = segs.evaluate_all("els => els.map(e => e.getBoundingClientRect().width)")
    titles = segs.evaluate_all("els => els.map(e => e.title)")
    counts = [int(t.split(", ")[1].split(" ")[0].replace(",", "")) for t in titles]
    assert sum(counts) == POOL_N
    total = sum(widths)
    for w, c in zip(sorted(widths), sorted(counts), strict=True):
        assert abs(w / total - c / sum(counts)) < 0.01
    assert "Largest groups in view" in embedded.locator("#gbar").get_attribute("aria-label")
    assert f"{max(counts):,}" in segs.first.get_attribute("title")
    embedded.locator("#gbar").click()  # the bar opens the section
    chip = embedded.locator("#groups button[data-g='0']")
    assert chip.is_visible()
    chip.click()  # picking still filters, and the other segments dim
    assert embedded.locator("#count").inner_text() == f"{POOL_N // 3:,} shown of {POOL_N:,}"
    assert embedded.locator("#gbar i.dim").count() == 2
    embedded.reload()  # the choice is remembered
    ready(embedded)
    assert embedded.locator("#gdet").evaluate("d => d.open")
    assert embedded.errors == [] and wide.errors == []


def test_groups_in_the_hash_open_filtered_and_survive_a_selection(open_page):
    page = open_page("#groups=-Aves")
    ready(page)
    assert layer(page, "pts")["cats"][0] == [1, 2]
    assert page.locator("#count").inner_text() == f"{POOL_N - POOL_N // 3:,} shown of {POOL_N:,}"
    page.evaluate("__deck.props.onClick({index: 7, layer: {id: 'pts'}})")
    page.wait_for_function("/^#groups=-Aves&id=\\d+$/.test(location.hash)")
    page.keyboard.press("Escape")
    assert page.evaluate("location.hash") == "#groups=-Aves"
    assert page.errors == []


def test_fit_to_selection_is_offered_and_zooms_only_on_click(open_page):
    page = open_page()
    ready(page)
    fit = page.get_by_role("button", name="Fit to selection")
    assert fit.is_hidden()
    before = page.evaluate("__deck.props.viewState")
    page.locator("#groups button[data-g='0']").click()
    assert fit.is_visible()
    assert page.evaluate("__deck.props.viewState") == before  # never zooms on its own
    fit.click()
    after = page.evaluate("__deck.props.viewState")
    # the fixture spreads each group over the whole layout: only "refit, close to before" shows
    assert after != before and abs(after["zoom"] - before["zoom"]) < 1
    page.get_by_role("button", name="All groups").click()
    assert fit.is_hidden()
    assert page.errors == []


def shown_in(page, name):
    return int(
        page.locator("#tree .tn", has_text=name).first.locator(".tc").inner_text().replace(",", "")
    )


def shown(page):
    return int(page.locator("#count").inner_text().split(" shown")[0].replace(",", ""))


def test_taxon_in_the_hash_keeps_everything_below_it(open_page):
    page = open_page("#taxa=900")  # Genus A holds three of the seven species
    ready(page)
    assert shown(page) == POOL_N * 3 // 7
    assert layer(page, "pts")["cats"][2] == [1]
    assert (
        page.locator("#selbar li").count() == 1
        and "Genus A" in page.locator("#selbar").inner_text()
    )
    page.locator("#selbar li .x").click()
    assert shown(page) == POOL_N and page.evaluate("location.hash") == ""
    assert page.errors == []


def test_taxon_search_picks_and_combines_with_group_chips_as_on_the_map(open_page):
    page = open_page()
    ready(page)
    page.locator("#q").fill("Genus B")
    page.locator("#sugg li").first.click()
    assert shown(page) == POOL_N * 4 // 7 and page.evaluate("location.hash") == "#taxa=901"
    page.locator("#q").fill("Genus A")
    page.locator("#sugg li").first.click()
    assert shown(page) == POOL_N and page.evaluate("location.hash") == "#taxa=901,900"
    page.get_by_role("button", name="Clear all").click()
    assert shown(page) == POOL_N and page.evaluate("location.hash") == ""
    # a picked group beside a taxon adds to it, a left-out one subtracts (CH.groupPass)
    page = open_page("#groups=Aves&taxa=900")
    ready(page)
    assert shown(page) == POOL_N // 3 + POOL_N * 3 // 7 - POOL_N // 7
    page = open_page("#groups=-Aves&taxa=900")
    ready(page)
    assert shown(page) == POOL_N * 3 // 7 - POOL_N // 7
    assert page.errors == []


def test_group_opens_to_its_ranks_and_nodes_take_the_chip_clicks(open_page):
    page = open_page()
    ready(page)
    page.locator("#groups .gt").first.click()
    assert page.locator("#tree .tl").all_inner_texts() == ["Genus B", "Genus A"]
    assert shown_in(page, "Genus A") + shown_in(page, "Genus B") == POOL_N // 3
    assert page.evaluate("location.hash") == ""
    page.get_by_role("button", name="Open Genus A").click()
    assert page.locator("#tree .tn").count() == 5 and page.evaluate("location.hash") == ""
    page.locator("#tree .tl", has_text="Genus A").click()
    assert page.evaluate("location.hash") == "#taxa=900" and shown(page) == POOL_N * 3 // 7
    page.locator("#tree .tl", has_text="Genus A").click()
    assert page.evaluate("location.hash") == "#taxa=-900"
    page.locator("#tree .tl", has_text="Genus A").click()
    assert page.evaluate("location.hash") == "" and shown(page) == POOL_N
    assert page.errors == []


def test_picking_from_the_search_box_opens_the_path_to_the_taxon(open_page):
    page = open_page()
    ready(page)
    page.locator("#q").fill("Taxon 4")
    page.locator("#sugg li").first.click()
    assert page.locator("#tree .tn[data-r] .tl[aria-pressed=true]").inner_text() == "Taxon 4"
    assert page.errors == []


def test_filters_the_page_does_not_apply_stay_in_the_hash(open_page):
    page = open_page("#months=8&area=abc&groups=Aves")
    ready(page)
    page.locator("#groups button[data-g='1']").click()
    assert page.evaluate("location.hash") == "#months=8&groups=Aves,Insecta&area=abc"
    assert page.errors == []


def bar_labels(page):
    return page.locator("#selbar li").all_inner_texts()


def test_months_and_dates_in_the_hash_filter_the_page_and_show_in_the_bar(open_page):
    aug = open_page("#months=8")
    ready(aug)
    sep = open_page("#months=9")
    ready(sep)
    assert shown(aug) > 0 and shown(sep) > 0
    assert shown(aug) + shown(sep) == POOL_N  # the fixture observes in August and September only
    assert layer(aug, "pts")["n"] == POOL_N
    assert any("August" in t for t in bar_labels(aug))
    late = open_page("#from=2026-09-01")
    ready(late)
    assert 0 < shown(late) <= shown(sep)
    assert any("Observed 2026-09-01 to" in t for t in bar_labels(late)), bar_labels(late)
    late.locator("#selbar li", has_text="Observed").locator("button.x").click()
    assert shown(late) == POOL_N
    assert "from=" not in late.evaluate("location.hash")
    assert aug.errors == [] and late.errors == []


def test_one_id_from_research_grade_filters_the_photo_space_as_on_the_map(open_page):
    near = open_page("#only=oneid")
    ready(near)
    far = open_page("#only=-oneid")
    ready(far)
    assert shown(near) == shown(far) == POOL_N // 2
    assert any("One ID from Research Grade" in t for t in bar_labels(near)), bar_labels(near)
    assert near.errors == [] and far.errors == []


def test_area_in_the_hash_filters_by_position_and_chips_count_what_is_left(open_page):
    ring = "[[-123.6,48,-123,48,-123,50,-123.6,50]]"
    h = open_page("").evaluate(f"MapArea.encode({ring})")
    west = open_page(f"#area={h}")
    ready(west)
    assert 0 < shown(west) < POOL_N
    chips = west.locator("#groups button[data-g]").all_inner_texts()
    assert sum(int(t.replace(",", "").split()[-1]) for t in chips) == shown(west)
    assert any("Drawn area" in t and "map only" not in t for t in bar_labels(west))
    assert west.evaluate("location.hash") == f"#area={h}"
    west.locator("#selbar li", has_text="Drawn area").locator("button.x").click()
    assert shown(west) == POOL_N
    assert west.errors == []


def test_filters_left_to_the_map_show_as_map_only_and_stay_in_the_hash(open_page):
    page = open_page("#park=1,2&bcpark=Foo&projects=bar&groups=Aves")
    ready(page)
    labels = bar_labels(page)
    assert sum("map only" in t for t in labels) == 3
    assert 0 < shown(page) < POOL_N
    page.locator("#groups button[data-g='1']").click()
    assert page.evaluate("location.hash") == "#groups=Aves,Insecta&park=1,2&bcpark=Foo&projects=bar"
    page.locator("#selbar li", has_text="BC park").locator("button.x").click()
    assert "bcpark" not in page.evaluate("location.hash")
    assert "park=1,2" in page.evaluate("location.hash")
    assert page.errors == []


def test_clear_all_resets_every_filter_the_bar_shows(open_page):
    page = open_page("#months=8&groups=Aves&park=1")
    ready(page)
    page.locator("#selbar button", has_text="Clear all").click()
    assert shown(page) == POOL_N
    assert page.evaluate("location.hash") == ""
    assert page.errors == []


def test_filters_in_the_hash_wait_for_the_join(browser, site):
    base, *_ = site
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    held = []
    page.route(
        "**/pool-*.bin*",
        lambda r: r.continue_() if "lookalike" in r.request.url else held.append(r),
    )
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    stub_inat(page, None)
    page.goto(f"{base}/embeddings.html?standalone=1#months=8&groups=Aves")
    page.wait_for_function("window.__deck && __deck.props.layers.length > 0")
    assert layer(page, "pts")["n"] == TOTAL
    # nothing is rewritten before the join
    assert page.evaluate("location.hash") == "#months=8&groups=Aves"
    for route in held:
        route.continue_()
    page.wait_for_function("document.getElementById('status').textContent === ''")
    assert 0 < shown(page) < POOL_N
    assert page.errors == []
    page.close()


def test_hash_changes_apply_in_place_including_back_and_forward(open_page):
    page = open_page("")
    ready(page)
    page.evaluate("window.marker = 1")
    page.evaluate("location.hash = '#months=8'")
    page.wait_for_function(
        f"!document.getElementById('count').textContent.startsWith('{POOL_N:,}')"
    )
    aug = shown(page)
    assert 0 < aug < POOL_N
    assert any("August" in t for t in bar_labels(page))
    page.go_back()
    page.wait_for_function(f"document.getElementById('count').textContent.startsWith('{POOL_N:,}')")
    page.go_forward()
    page.wait_for_function(f"document.getElementById('count').textContent.startsWith('{aug:,}')")
    assert page.evaluate("window.marker") == 1  # nothing reloaded
    assert page.errors == []
