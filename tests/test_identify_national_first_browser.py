"""The national Identify page's first cards: All needing ID (level 6) drawn from the first file
while the pool shards load, the same cards in the same order the loaded page shows. iNaturalist is
stubbed."""

import re

import numpy as np
import pytest

from what_to_id import page_identify, pool_levels

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_first_browser as fb
from .embeddings_fixture import pool_frame

browser = eb.browser
site = ib.site


def national_frame():
    """1,500 records on a 6 degree grid: one cell far busier than the rest, cells of one or two
    records, records on the cell lines (their decoded place decides the cell), the oldest cells
    holding the highest ids last, and every record level 0 (an unlevelled national pool)."""
    rng = np.random.default_rng(7)
    lon = np.concatenate(
        [
            np.full(700, -123.0),
            rng.uniform(-126, -60, 700),
            np.tile([-120.0, -114.0, -108.0, -90.0, -66.0], 20),
        ]
    )
    lat = np.concatenate(
        [np.full(700, 49.0), rng.uniform(42, 60, 700), np.tile([48.0, 54.0, 60.0, 42.0], 25)]
    )
    lon[-1], lat[-1] = -60.0, 60.0  # the bbox corner
    lon[-2], lat[-2] = -126.0, 42.0  # the other
    ids = rng.choice(2**31, len(lon), replace=False) + 1
    ids[700:710] = np.arange(1, 11)  # cells whose newest record is old
    frame = pool_frame(ids)
    return frame.assign(lon=lon, lat=lat)


@pytest.fixture(scope="module")
def national(tmp_path_factory):
    pytest.importorskip("pyarrow")
    frame = national_frame()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_identify, "PLACE_ID", 6712)
        server, pts = ib.serve(
            tmp_path_factory.mktemp("national-first"),
            frame,
            np.zeros(len(frame), dtype="float32"),
            levels=np.zeros(len(frame), dtype="int8"),
        )
    yield f"http://127.0.0.1:{server.server_port}", pts
    server.shutdown()


def test_the_first_file_holds_the_order_the_loaded_page_shows(browser, national):
    base, pts = national
    state = fb.first_lists(base)[""]
    rows = state["rows"][6]
    assert len(rows) == pool_levels.FIRST_ROWS < len(pts) and state["total"][6] == len(pts)
    assert not any(state["total"][1:6]) and state["n"][6] == len(pts)
    page = ib.open_identify(browser, base)
    page.wait_for_function("__identify.total()[6] > 0")
    assert page.evaluate("__identify.level()") == 6
    view = page.evaluate("__identify.view()[6]")
    assert len(view) == len(pts) and sorted(view) == sorted(pts["id"])
    assert [r[0] for r in rows] == view[: len(rows)]  # the JS order, spread over the cells
    assert view != sorted(view, reverse=True)  # a real spread, not newest first
    assert page.errors == []


def test_the_first_cards_show_before_the_records_and_stay_when_they_land(browser, national):
    base, _ = national
    want = [r[0] for r in fb.first_lists(base)[""]["rows"][6]]
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(re.compile(r"/pool-\d+\.\w+\.bin"), lambda r: held.append(r))
    with page.expect_request(re.compile(r"/pool-\d+\.\w+\.bin")):  # after the first row's photos
        page.goto(f"{base}/identify.html")
    early = fb.cards(page)
    assert early and [c[0] for c in early] == want[: len(early)]
    assert "loading all" in page.locator("#status").inner_text()
    assert page.evaluate("window.__identify") is None and held
    for r in held:
        r.continue_()
    page.wait_for_function("window.__identify")
    page.wait_for_selector("#grid .card .ph img")
    assert [c[0] for c in fb.cards(page)][: len(early)] == want[: len(early)]
    assert fb.cards(page)[: len(early)] == early  # the same cards, not redrawn in another order
    assert page.evaluate("__identify.view()[6]")[: len(want)] == want
    assert page.errors == []


def test_the_first_cards_have_photos_before_the_records_land(browser, national):
    base, _ = national
    want = [r[0] for r in fb.first_lists(base)[""]["rows"][6]]
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)  # nothing left
    held = []
    page.route(re.compile(r"/pool-\d+\.\w+\.bin"), lambda r: held.append(r))
    with page.expect_response("https://api.inaturalist.org/v1/observations*"):
        page.goto(f"{base}/identify.html")
    page.wait_for_function("document.querySelectorAll('#grid .card .ph img').length > 0")
    n = len(fb.cards(page))
    page.wait_for_function(f"document.querySelectorAll('#grid .card .ph img').length === {n}")
    for _ in range(100):  # the pool files are asked for after the first row's photos
        if held:
            break
        page.wait_for_timeout(100)
    assert page.evaluate("window.__identify") is None and held  # the pool has not loaded
    assert [c[0] for c in fb.cards(page)] == want[:n]
    assert "Loading photo" not in page.locator("#grid").inner_text()
    assert page.errors == []
    for r in held:
        r.continue_()
    page.wait_for_function("window.__identify")


def test_a_first_card_that_left_is_refilled_before_the_records_land(browser, national):
    base, _ = national
    want = [r[0] for r in fb.first_lists(base)[""]["rows"][6]]
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, want[0])  # the first card's record is Research Grade
    held = []
    page.route(re.compile(r"/pool-\d+\.\w+\.bin"), lambda r: held.append(r))
    with page.expect_response("https://api.inaturalist.org/v1/observations*"):
        page.goto(f"{base}/identify.html")
    page.wait_for_timeout(500)  # the answer lands
    assert page.errors == []
    page.wait_for_function("document.querySelectorAll('#grid .card .ph img').length > 0")
    n = len(fb.cards(page))
    for _ in range(100):  # the pool files are asked for after the first row's photos
        if held:
            break
        page.wait_for_timeout(100)
    assert page.evaluate("window.__identify") is None and held  # the pool has not loaded
    page.wait_for_function(f"document.querySelectorAll('#grid .card .ph img').length === {n}")
    ids = [c[0] for c in fb.cards(page)]
    assert ids == [want[n], *want[1:n]]  # the next record of the list took the slot
    assert len(set(ids)) == n and "Loading photo" not in page.locator("#grid").inner_text()
    assert page.errors == []
    for r in held:
        r.continue_()
    page.wait_for_function("window.__identify")
    page.wait_for_selector("#grid .card .ph img")
    ids = [c[0] for c in fb.cards(page)]
    assert len(set(ids)) == len(ids) and want[0] not in ids
    assert page.errors == []


def test_the_snapshot_paints_the_first_cards_before_inaturalist_answers(
    browser, national, tmp_path, monkeypatch
):
    base, _ = national
    want = [r[0] for r in fb.first_lists(base)[""]["rows"][6]]
    snap = fb.snap_of(tmp_path, base)
    assert [o["id"] for o in snap] == want[: page_identify.SNAP_N]
    monkeypatch.setattr(page_identify, "PLACE_ID", 6712)
    html = page_identify.render(
        "map.html", None, fb.meta_files(base)["first"], snap=snap, levelled=False
    )
    stale = want[0]  # it left Needs ID after the build
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, stale)
    held = []
    page.route("https://api.inaturalist.org/v1/observations*", lambda r: held.append(r))
    page.route(f"{base}/identify.html", lambda r: r.fulfill(body=html, content_type="text/html"))
    page.goto(f"{base}/identify.html")
    page.wait_for_function(
        "document.querySelectorAll('#grid .card').length > 0 && "
        "[...document.querySelectorAll('#grid .card')].every(c => c.querySelector('.ph img'))"
    )
    assert held  # the API has not answered
    for i, c in enumerate(fb.cards(page)):
        src = page.locator("#grid .card").nth(i).locator(".ph img").get_attribute("src")
        assert c[0] == want[i] and f"/photos/{c[0]}/medium." in src
    for r in held:
        r.fallback()
    page.wait_for_function(f"!document.querySelector('#grid .card[data-id=\"{stale}\"]')")
    page.wait_for_selector("#grid .card .ph img")
    ids = [c[0] for c in fb.cards(page)]
    assert len(set(ids)) == len(ids) and stale not in ids
    assert page.errors == []
    page.close()


@pytest.mark.parametrize(
    "hash_", ["#look=nobody", "#risk=1", "#prov=Quebec", "#groups=Aves", "#months=9"]
)
def test_another_state_waits_for_the_records(browser, national, hash_):
    base, _ = national
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(re.compile(r"/pool-\d+\.\w+\.bin"), lambda r: held.append(r))
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_function("document.getElementById('status').textContent.includes('Loading all')")
    page.wait_for_timeout(2500)  # past the bulk files' wait for the first paint
    assert not page.locator("#grid .card").count() and held
    for r in held:
        r.continue_()
    page.wait_for_function("window.__identify")
    assert page.errors == []


def test_a_kept_login_waits_for_the_records(browser, national):
    base, _ = national
    ctx = browser.new_context(viewport={"width": 380, "height": 800})
    ctx.add_init_script(
        "localStorage.setItem('wtid.user', JSON.stringify({user: 'x', t: Date.now()}))"
    )
    page = ctx.new_page()
    eb.stub_inat(page, None)
    held = []
    page.route(re.compile(r"/pool-\d+\.\w+\.bin"), lambda r: held.append(r))
    page.goto(f"{base}/identify.html")
    page.wait_for_timeout(2500)
    assert not page.locator("#grid .card").count() and held
    ctx.close()


def test_the_bc_first_file_has_no_level_6(site):
    base, _ = site
    state = fb.first_lists(base)[""]
    assert all(len(state[k]) == 6 for k in ("total", "n", "rows"))  # levels 0 to 5, as before
    assert all(
        len(s[k]) == 6 for s in fb.first_lists(base).values() for k in ("total", "n", "rows")
    )


def test_spread_first_takes_one_record_in_turn_from_each_cell():
    ids = np.array([9, 8, 7, 6, 5, 4])
    lon = np.array([-1, 7, -1, 7, 13, -1], np.float32)  # cells -1 (9, 7, 4), 7 (8, 6), 13 (5)
    lat = np.zeros(6, np.float32)
    assert ids[pool_levels.spread_first(ids, lon, lat)].tolist() == [9, 8, 5, 7, 6, 4]
