"""Identify's first cards (pool-levels-first.bin) in Chromium: drawn while the pool shards load, the
same rows the page builds once they land. iNaturalist is stubbed."""

import gzip
import json
import re
import urllib.request

import pytest

from what_to_id import page_identify, site_files

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_narrow_browser as nb

browser = eb.browser
site = ib.site
open_identify = ib.open_identify


def first_file(base, key="first"):
    """The first file, its "s" joined with the second file's (each one group)."""
    with urllib.request.urlopen(f"{base}/{site_files.MAP_NAME}") as r:
        files = site_files.read_meta(r.read().decode())["files"]
    with urllib.request.urlopen(f"{base}/{files[key]}") as r:
        head = json.loads(gzip.decompress(r.read()))
    if key == "first":
        head["s"] |= first_file(base, "first_more")["s"]
    return head


def first_lists(base):
    return first_file(base)["s"]


@pytest.mark.parametrize("hash_", ["", "#groups=Aves"])
def test_the_first_lists_are_the_lists_the_page_builds(browser, site, hash_):
    base, _ = site
    want = first_lists(base)[hash_[1:]]
    page = open_identify(browser, base, hash_ + ("&" if hash_ else "#") + "mix=off&lvl=3")
    page.wait_for_load_state(
        "networkidle"
    )  # the look-alikes land after the records: level 3's cap reads them
    view, total = page.evaluate("__identify.view()"), page.evaluate("__identify.total()")
    for lv in (1, 3):
        assert total[lv] == want["total"][lv]
        assert [r[0] for r in want["rows"][lv]] == view[lv][:200] and want["n"][lv] == len(view[lv])
    # Might be wrong is the level lists of its kinds, one after another
    kinds = [k for k, _ in page_identify.KINDS]
    assert total[5] == sum(want["total"][k] for k in kinds)
    rows = {k: [r[0] for r in want["rows"][k]] for k in kinds}
    assert all(want["n"][k] == len(rows[k]) for k in kinds)  # whole, under the 200 a list holds
    assert view[5] == [i for k in kinds for i in rows[k]]
    assert page.errors == []


def cards(page):
    return page.eval_on_selector_all(
        "#grid .card",
        "l => l.map(e => [+e.dataset.id, e.querySelector('.title').textContent, "
        "(e.querySelector('.sp') || {}).textContent || ''])",
    )


def hold_checklist(page):
    """Hold the range checklist: its tiers re-rank the cards when they land, after the records."""
    held = []
    page.route(re.compile(r"/checklist_\d+m_\w+\.png"), lambda r: held.append(r))
    return held


def test_the_first_cards_show_before_the_records_and_stay_when_they_land(browser, site):
    base, _ = site
    head = first_file(base)
    first = head["s"]
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    tiers = hold_checklist(page)
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_selector("#grid .card .ph img")
    early = cards(page)
    assert [c[0] for c in early] == [r[0] for r in first[""]["rows"][1][:12]]
    assert any(c[2] for c in early)  # a cut species offers the rest of its records
    assert page.locator("#status").inner_text() == "2,100 records"
    page.wait_for_timeout(500)
    assert page.evaluate("window.__identify") is None and not held  # nothing needs them yet
    # the life-form row comes with the first cards (the first file's group totals)
    row = "[...document.querySelectorAll('#cats .cat')].map(b => [b.textContent, b.ariaPressed])"
    tabs = page.evaluate(row)
    assert len(tabs) == len(head["groups"]) + 1 and tabs[0] == ["All", "true"]
    assert page.locator("#cats .cat:disabled").count() == 0  # a tab opens its own first list
    page.evaluate("location.hash = 'groups=Aves&lvl=1'")  # another first list
    aves = first["groups=Aves"]["rows"][1][0][0]
    page.wait_for_function(f"+document.querySelector('#grid .card').dataset.id === {aves}")
    page.evaluate("location.hash = 'months=9&lvl=1'")  # none built: it waits for the records
    page.wait_for_function("!document.querySelector('#grid .card')")
    assert "Loading all the records" in page.locator("#status").inner_text()
    page.evaluate("location.hash = 'lvl=1'")
    page.wait_for_selector("#grid .card .ph img")
    assert cards(page) == early
    page.evaluate("document.querySelector('#more').scrollIntoView()")  # read on, as a scroll does
    page.wait_for_function(f"document.querySelectorAll('#grid .card').length > {len(early)}")
    page.evaluate("scrollTo(0, 600)")
    drawn, y = cards(page), page.evaluate("scrollY")
    assert len(drawn) > len(early) and y > 0
    eb.land(page, held)
    page.wait_for_selector("#grid .card .ph img")
    assert page.evaluate(row) == tabs and page.locator("#cats .cat:disabled").count() == 0
    assert cards(page) == drawn and page.evaluate("scrollY") == y  # the same cards, where they were
    assert page.locator("#status").inner_text().startswith("2,100 ")
    for r in tiers:  # the tiers land last and may re-rank
        r.continue_()
    assert page.errors == []


def test_narrow_it_down_opens_without_the_records_and_stays_when_they_land(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 1000, "height": 800})
    page.errors, asked = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.on("request", lambda r: asked.append(r.url))
    page.goto(f"{base}/identify.html#lvl=3&mix=off")
    page.wait_for_selector("#grid .card .ph img")
    early, tab = cards(page), page.locator("#tab3").inner_text()
    assert [c[0] for c in early] == [r[0] for r in first_lists(base)[""]["rows"][3][: len(early)]]
    titles = [c[1] for c in early]
    # the words of a loaded card: its place in the level and its runner-up
    assert all(re.search(r"Best [15]%", t) and "vs " in t for t in titles)
    page.wait_for_timeout(500)
    assert not [u for u in asked if eb.POOL_FILE.search(u) or "levels-why" in u]
    page.evaluate("document.dispatchEvent(new Event('wtid-pool'))")
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    page.wait_for_load_state("networkidle")
    assert cards(page)[: len(early)] == early and page.locator("#tab3").inner_text() == tab
    assert page.errors == []


def test_a_cold_group_paints_its_cards_from_the_second_file_before_the_records(browser, site):
    base, _ = site
    two = first_file(base, "first_more")["s"]
    assert "groups=Aves" in two and "" not in two  # the cold default's file holds "" only
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    hold_checklist(page)  # its tiers may re-rank the cards
    page.goto(f"{base}/identify.html#groups=Aves&lvl=1")
    page.wait_for_selector("#grid .card")
    want = first_lists(base)["groups=Aves"]["rows"][1]
    got = cards(page)
    assert [c[0] for c in got] == [r[0] for r in want[:12]]
    assert all(c[1] for c in got)  # the names come from the second file's taxa
    assert page.evaluate("window.__identify") is None
    pressed = "[...document.querySelectorAll('#cats .cat')].map(b => b.ariaPressed)"
    assert page.evaluate(pressed).count("true") == 1 and page.evaluate(pressed)[0] == "false"
    eb.land(page, held)
    page.wait_for_selector("#grid .card .ph img")
    assert [c[0] for c in cards(page)][:12] == [r[0] for r in want[:12]]
    assert page.errors == []


def test_a_life_form_pressed_first_shows_its_own_list_and_asks_for_nothing_more(browser, site):
    base, _ = site
    first = first_lists(base)
    page = browser.new_page(viewport={"width": 1000, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    asked = []
    page.on("request", lambda r: asked.append(r.url))
    page.goto(f"{base}/identify.html#lvl=1&mix=off")  # best first, no visitor's own order
    page.wait_for_selector("#grid .card .ph img")
    page.click("#cats .cat:has-text('Birds')")
    want = [r[0] for r in first["groups=Aves"]["rows"][1][:12]]
    page.wait_for_function(f"+document.querySelector('#grid .card').dataset.id === {want[0]}")
    assert [c[0] for c in cards(page)] == want
    assert "groups=Aves" in page.evaluate("location.hash")
    page.wait_for_timeout(500)
    assert not [u for u in asked if eb.POOL_FILE.search(u)]
    # the records, once something needs them, keep the choice and the cards
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    assert [c[0] for c in cards(page)] == want
    assert page.errors == []


def test_a_species_picked_from_a_first_card_shows_once_the_records_land(browser, site):
    base, pts = site
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{base}/identify.html#lvl=1")
    link = page.locator("#grid .card .sp").first
    rid = int(link.locator("xpath=ancestor::li[1]").get_attribute("data-id"))
    link.click()
    assert "taxa=" in page.evaluate("location.hash") and not page.locator("#grid .card").count()
    eb.land(page, held)
    taxon = dict(zip(pts["id"], pts["taxon_id"], strict=True))
    assert {taxon[i] for i in page.evaluate("__identify.view()[1]")} == {taxon[rid]}
    assert page.errors == []


def watch(page):
    """Each request's file name and whether a first card was in the DOM when it started."""
    seen = []
    page.on(
        "request",
        lambda r: seen.append(
            (r.url.rsplit("/", 1)[-1], page.evaluate("!!document.querySelector('#grid .card')"))
        ),
    )
    return seen


def meta_files(base):
    with urllib.request.urlopen(f"{base}/{site_files.MAP_NAME}") as r:
        return site_files.read_meta(r.read().decode())["files"]


def test_the_bulk_files_wait_for_the_first_card(browser, site):
    base, pts = site
    files = meta_files(base)
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    seen = watch(page)
    page.goto(f"{base}/identify.html#lvl=1&sort=conf&conf=all")
    page.wait_for_function(eb.POOL)
    page.wait_for_load_state("networkidle")
    names = [n for n, _ in seen]
    assert files["first"] in names
    assert not [n for n in names if re.fullmatch(r"pool-\d+\.\w+\.bin", n)]  # no shard
    bulk = [files["rows"], files["places"], files["levels"], files["pct"], files["looks"]]
    assert set(bulk) <= set(names) and all(up for n, up in seen if n in bulk)
    # the percentiles and look-alikes follow the records in the background: the count reads both
    # (the rank waits for level 3)
    assert files["rank"] not in names
    tab3 = "document.querySelector('#tab3 b').textContent"
    page.wait_for_function(f"/\\d/.test({tab3})")
    other = open_identify(browser, base, "#lvl=3&sort=conf&conf=all")
    other.wait_for_load_state("networkidle")
    assert page.evaluate(tab3) == other.evaluate(tab3) != "0"
    # the preloads are the page's own downloads: one request each
    assert names.count(files["first"]) == 1 and names.count("map-meta.json") == 1
    with page.expect_request(lambda r: r.url.endswith(files["rank"])):
        page.click("#tab3")  # strict rank order on level 3
    rank = dict(zip(pts["id"].tolist(), nb.rank_plane(base).tolist(), strict=True))
    page.wait_for_function(
        """rank => {
            const got = __identify.view()[3].map(i => rank[i]);
            return got[0] === 0 && got.every((r, k) => !k || got[k - 1] <= r);
        }""",
        arg={str(i): r for i, r in rank.items()},
    )
    assert page.errors == []


def test_a_second_visit_paints_the_kept_photos_before_inaturalist_answers(browser, site):
    base, _ = site
    ctx = browser.new_context(viewport={"width": 380, "height": 800})
    page = ctx.new_page()
    eb.stub_inat(page, None)
    hold_checklist(page)  # no re-rank under the first card read here
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_function("localStorage.getItem('wtid-identify-obs')")
    first = int(page.locator("#grid .card").first.get_attribute("data-id"))
    page.close()
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, first)  # it left Needs ID since the last visit
    held = []
    page.route("https://api.inaturalist.org/v1/observations*", lambda r: held.append(r))
    hold_checklist(page)
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_selector("#grid .card .ph img")
    assert held and int(page.locator("#grid .card").first.get_attribute("data-id")) == first
    # the first row (two columns at this width) loads at once and first
    imgs = "[...document.querySelectorAll('#grid .card .ph img')].slice(0, 3)"
    got = page.evaluate(f"{imgs}.map(i => [i.loading, i.fetchPriority])")
    assert got == [["eager", "high"], ["eager", "high"], ["lazy", "auto"]]
    for r in held:
        r.fallback()
    page.wait_for_function(f"!document.querySelector('#grid .card[data-id=\"{first}\"]')")
    assert page.errors == []
    ctx.close()


def test_the_bulk_files_wait_for_the_first_rows_photos(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route("https://static.inaturalist.org/**", lambda r: held.append(r))
    seen = watch(page)
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_selector("#grid .card .ph img")
    page.evaluate("document.dispatchEvent(new Event('wtid-pool'))")
    page.wait_for_timeout(500)
    assert held and not [n for n, _ in seen if eb.POOL_FILE.fullmatch("/" + n)]
    for r in held:
        r.fallback()
    page.wait_for_function(eb.POOL)
    assert page.errors == []


def test_a_first_card_opens_its_panel_without_the_records(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 1300, "height": 800})
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{base}/identify.html#lvl=1")
    card = page.locator("#grid .card").first
    rec = card.get_attribute("data-id")
    card.locator(".ph").click()
    page.wait_for_selector("body.cpon #cpanel")
    page.wait_for_selector(f'#cpanel a[href*="/observations/{rec}"]')
    assert not held
    page.evaluate("document.dispatchEvent(new Event('wtid-pool'))")  # they land under the panel
    page.wait_for_timeout(300)
    eb.land(page, held)
    assert page.locator(f'#cpanel a[href*="/observations/{rec}"]').count()


def test_a_card_opened_before_the_second_first_file_asks_for_no_records(browser, site):
    """The open card is in the address: a file landing later must not take it for a shared one."""
    base, _ = site
    with urllib.request.urlopen(f"{base}/{site_files.MAP_NAME}") as r:
        second = site_files.read_meta(r.read().decode())["files"]["first_more"]
    page = browser.new_page(viewport={"width": 1300, "height": 800})
    eb.stub_inat(page, None)
    pool, more = [], []
    page.route(eb.POOL_FILE, lambda r: pool.append(r))
    page.route(f"**/{second}", lambda r: more.append(r))
    page.goto(f"{base}/identify.html#lvl=1")
    page.locator("#grid .card .ph").first.click()
    page.wait_for_selector("body.cpon #cpanel")
    assert "record=" in page.url and more
    with page.expect_response(f"**/{second}"):
        more.pop().continue_()
    page.wait_for_timeout(500)
    assert not pool


@pytest.mark.parametrize("drawn", [True, False])
def test_a_records_address_opens_its_card_before_the_records(browser, site, drawn):
    """Where a sign in from an open card comes back to: the records take a phone half a minute."""
    base, _ = site
    rows = first_lists(base)[""]["rows"][1]
    rec = rows[1 if drawn else -1][0]
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{base}/identify.html#lvl=1&record={rec}")
    if not drawn:
        assert len(rows) > 12  # past the first cards
    opened = f'body.cpon #cpobs[data-id="{rec}"]'
    page.wait_for_selector(opened, timeout=10000)
    page.wait_for_selector(f'#cpanel a[href*="/observations/{rec}"]')
    assert held and not page.evaluate("!!window.__identify")
    eb.land(page, held)
    page.wait_for_selector(f'#grid .card.cur[data-id="{rec}"][data-i]', state="attached")
    assert page.locator(opened).count() and page.url.endswith(f"record={rec}")
    assert page.locator(f'#grid .card[data-id="{rec}"]').count() == 1
    assert page.errors == []


def test_a_card_closed_before_the_records_land_stays_closed(browser, site):
    base, _ = site
    rec = first_lists(base)[""]["rows"][1][1][0]
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{base}/identify.html#lvl=1&record={rec}")
    page.wait_for_selector("body.cpon #cpanel", timeout=10000)
    page.click("#cpx")
    eb.land(page, held)
    page.wait_for_load_state("networkidle")
    assert not page.locator("body.cpon").count() and "record=" not in page.url


def snap_of(tmp_path, base, fetch=None):
    """page_identify.snapshot of the site's first file, every record Needs ID unless `fetch`."""
    with urllib.request.urlopen(f"{base}/{meta_files(base)['first']}") as r:
        (tmp_path / "first.bin").write_bytes(r.read())

    def obs(ids):
        return [
            {
                "id": i,
                "quality_grade": "needs_id",
                "photos": [{"url": f"https://static.inaturalist.org/photos/{i}/square.jpg"}],
                "taxon": {"id": 1, "name": f"Taxon {i}", "rank_level": 10},
                "identifications": [{"current": True, "taxon": {"rank_level": 10}}],
            }
            for i in ids
        ]

    return page_identify.snapshot(tmp_path / "first.bin", fetch or obs)


def test_a_failed_snapshot_fetch_is_no_snapshot(site, tmp_path):
    def down(ids):
        raise OSError("offline")

    assert snap_of(tmp_path, site[0], down) == []


def first_with(tmp_path, total, rows):
    """A first file holding only the default list's `total` and `rows`."""
    path = tmp_path / "first.bin"
    path.write_bytes(
        gzip.compress(json.dumps({"s": {"": {"total": total, "rows": rows}}}).encode())
    )
    return path


def test_the_snapshot_of_an_unlevelled_pool_is_its_first_level_6_rows(tmp_path):
    asked = []
    rows = [[i, 0] for i in range(100, 100 + page_identify.SNAP_N + 5)]
    first = first_with(tmp_path, [0] * 6 + [len(rows)], [[]] * 6 + [rows])
    assert page_identify.snapshot(first, lambda ids: asked.append(ids) or []) == []
    assert asked == [[r[0] for r in rows[: page_identify.SNAP_N]]]


def test_the_snapshot_of_a_levelled_pool_is_its_first_level_with_records(tmp_path):
    asked = []
    first = first_with(tmp_path, [0, 1, 0, 1, 0, 0, 9], [[], [[1]], [], [[2]], [], [], [[3]]])
    page_identify.snapshot(first, lambda ids: asked.append(ids) or [])
    assert asked == [[1]]  # Easy confirms, not the level 6 list
    first = first_with(tmp_path, [0, 0, 0, 0, 0, 0], [[]] * 6)
    page_identify.snapshot(first, lambda ids: asked.append(ids) or [])
    assert asked[1:] == [[]]  # no records: the Might be wrong list, as the page opens


def test_the_snapshot_of_a_pool_with_no_rows_is_empty(tmp_path):
    first = first_with(tmp_path, [0] * 7, [[]] * 7)
    assert page_identify.snapshot(first, lambda ids: []) == []


def test_the_snapshot_paints_before_inaturalist_answers_and_is_checked(browser, site, tmp_path):
    base, _ = site
    snap = snap_of(tmp_path, base)
    want = [r[0] for r in first_lists(base)[""]["rows"][1][: page_identify.SNAP_N]]
    assert [o["id"] for o in snap] == want and snap[0]["s"] == 1
    stale = want[0]  # it left Needs ID after the build
    html = page_identify.render("map.html", None, meta_files(base)["first"], snap=snap)
    page = browser.new_context(viewport={"width": 380, "height": 800}).new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, stale)
    held = []
    page.route("https://api.inaturalist.org/v1/observations*", lambda r: held.append(r))
    page.route(f"{base}/identify.html", lambda r: r.fulfill(body=html, content_type="text/html"))
    hold_checklist(page)
    page.goto(f"{base}/identify.html")
    page.wait_for_selector("#grid .card .ph img")
    src = page.locator("#grid .card").first.locator(".ph img").get_attribute("src")
    assert held and f"/photos/{stale}/medium." in src
    for r in held:
        r.fallback()
    page.wait_for_function(f"!document.querySelector('#grid .card[data-id=\"{stale}\"]')")
    assert page.errors == []
    page.context.close()


def test_the_count_says_loading_and_the_grid_is_busy_until_the_cards_land(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 380, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(re.compile(r"/pool-[\w-]+\.\w+\.bin"), lambda r: held.append(r))  # no first cards
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_function("document.getElementById('count').textContent === 'Loading records…'")
    assert page.get_attribute("#grid", "aria-busy") == "true" and page.locator("#none").is_hidden()
    for r in held:
        r.continue_()
    page.wait_for_selector("#grid .card")
    page.wait_for_function("/ cards/.test(document.getElementById('count').textContent)")
    assert page.get_attribute("#grid", "aria-busy") is None
    assert page.errors == []


def test_show_all_pressed_on_the_first_cards_is_taken_once_the_records_land(browser, site):
    page = ib.open_identify(browser, site[0], "#lvl=3", size=(390, 844), touch=True)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.evaluate("caches.delete('wtid-data')")
    page.reload()
    page.wait_for_selector("#grid .card")
    assert page.inner_text("#showall") == "Show all"  # with the first cards, not after them
    page.click("#showall")
    assert not page.evaluate("!!window.__identify")
    eb.land(page, held)
    page.wait_for_function("document.getElementById('showall').textContent === 'Best 5% only'")
    assert "conf=all" in page.url
    assert page.errors == []
