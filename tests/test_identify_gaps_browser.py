"""Identify's Prioritize popover: the filters (Best x%, survey days range), the weighted
prioritizers, the base order, the badges as shortcuts, the hash and the fall back when the
where-to-blitz checklist does not load. The old sort= and conf= links order as before. iNaturalist
and where-to-blitz are stubbed."""

import gzip
import json
import re
import struct
import zlib

import numpy as np

from what_to_id import page_identify, pool_levels, site_files

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_first_browser as fb
from .test_identify_narrow_browser import rank_plane

browser = eb.browser
site = ib.site

DIR = "https://pollocklab.github.io/where-to-blitz/cluster_results/checklist/"
LATTICE = {"ncol": 220, "nrow": 181, "res_m": 25000, "x0": -2150000, "y1": 4300000}


def png(w, h, rgba):
    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data))

    raw = b"".join(b"\0" + rgba[r].tobytes() for r in range(h))
    head = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", head)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def checklist_png():
    """Opaque cells whose observer-days cycle 4, 22, 40 with the cell, so all three tiers occur."""
    h, w = LATTICE["nrow"], LATTICE["ncol"]
    days = np.array([4, 22, 40])[(np.arange(w)[None, :] + np.arange(h)[:, None]) % 3]
    img = np.zeros((h, w, 4), np.uint8)
    img[..., 1], img[..., 2], img[..., 3] = days // 256, days % 256, 255
    return png(w, h, img)


def checklist(url):
    """The stub layer's bytes at url, as survey_gap.fetch reads the live one's."""
    groups = {g: {"png": f"{g}.png"} for g in ("All biodiversity", "Aves", "Insecta", "Plantae")}
    sidecar = {
        "schema_version": 3,
        "rule_of_thumb_units": 30,
        "tiers": {"25000": {"lattice": LATTICE, "groups": groups}},
    }
    return json.dumps(sidecar).encode() if url.endswith("checklist.json") else checklist_png()


def stub_checklist(page, fail=False):
    cors = {"access-control-allow-origin": "*"}
    tile = checklist_png()

    def route(r):
        if fail:
            return r.fulfill(status=500, headers=cors)
        if r.request.url.endswith("checklist.json"):
            return r.fulfill(
                body=checklist(DIR + "checklist.json"),
                content_type="application/json",
                headers=cors,
            )
        return r.fulfill(body=tile, content_type="image/png", headers=cors)

    page.route(DIR + "**", route)


def open_level_3(browser, base, hash_="#lvl=3", fail=False):
    page = browser.new_page(viewport={"width": 600, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    stub_checklist(page, fail)
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    # level 3's cap reads the suggestions: before they land the view is longer and ordered apart
    page.wait_for_function("__identify.looked()")
    return page


def view(page):
    return page.evaluate("__identify.view()")[3]


LIMITS = {"1": 0, "5": 1, "25": 2, "all": 3}


def slide(page, sel, value):
    """Drag a range input to value: an input event for the live order, a change for the release."""
    page.eval_on_selector(
        sel,
        "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', {bubbles: true}));"
        " e.dispatchEvent(new Event('change', {bubbles: true})); }",
        value,
    )


def settle(page):
    """The checklist read (or failed): the summary has stopped saying it is reading."""
    page.wait_for_function("!document.getElementById('psum').textContent.includes('reading')")


def open_with(browser, base, hash_, fail=False):
    page = open_level_3(browser, base, "#lvl=3" + hash_, fail)
    settle(page)
    page.wait_for_selector("#grid .card")
    return page


def ranks(base, pts):
    n3 = int((pts["level"] == 3).sum())
    rank = dict(zip(pts["id"].tolist(), rank_plane(base).tolist(), strict=True))
    return n3, rank, lambda i: int(np.searchsorted([0.01, 0.05, 0.25], (rank[i] + 1) / n3))


def test_each_sort_state_orders_level_3_as_it_says(browser, site):
    base, pts = site
    n3, rank, band = ranks(base, pts)
    keys = {
        "&sort=conf": lambda i, t: (rank[i],),
        "&sort=gaps": lambda i, t: (-t, rank[i]),
        "&sort=conf,gaps": lambda i, t: (band(i) - t, band(i), rank[i]),
    }
    for sort, key in keys.items():
        page = open_with(browser, base, "&conf=all" + sort)
        ids = view(page)
        tier = {i: page.evaluate(f"__identify.gap({i})") for i in ids}
        assert [key(i, tier[i]) for i in ids] == sorted(key(i, tier[i]) for i in ids), sort
        assert page.errors == []
        page.close()
    page = open_with(browser, base, "&conf=all&sort=conf,gaps")  # the blend lets a gap outrank
    # over every level 3 record: the cap by suggestion leaves this fixture (3 look-alikes) a handful
    ids = sorted(pts["id"][pts["level"] == 3].tolist(), key=lambda i: rank[i])
    tier = {i: page.evaluate(f"__identify.gap({i})") for i in ids}
    ids.sort(key=lambda i: (band(i) - tier[i], band(i), rank[i]))
    blend = [(band(i), tier[i]) for i in ids]
    assert any(a[0] > b[0] for a, b in zip(blend, blend[1:], strict=False))


def test_all_prioritizers_off_orders_by_the_base_newest_first(browser, site):
    base, _ = site
    for hash_, newest in (
        ("&pri=none", True),
        ("&pri=none&base=new", True),
        ("&pri=none&base=old", False),
    ):
        page = open_with(browser, base, "&conf=all" + hash_)
        ids = view(page)
        assert len(ids) > 3 and ids == sorted(ids, reverse=newest), hash_  # id is newest first
        # Newest is a preset, oldest is Custom
        assert page.eval_on_selector("#psum", "e => e.hidden") == newest
        assert (
            page.inner_text("#sortb")
            .strip()
            .startswith("Sort: Newest" if newest else "Sort: Custom")
        )
        assert page.errors == []
        page.close()
    page = open_with(browser, base, "&conf=all&pri=none&base=rand:7")
    first = view(page)
    page.close()
    page = open_with(browser, base, "&conf=all&pri=none&base=rand:7")
    assert view(page) == first and first != sorted(first, reverse=True)  # the seed fixes it
    assert page.errors == []


def test_the_confidence_filter_keeps_its_top_percent_before_ordering(browser, site):
    base, pts = site
    n3, rank, band = ranks(base, pts)
    level3 = pts["id"][pts["level"] == 3].tolist()
    for value, pct in {"1": 1, "5": 5, "10": 10, "25": 25, "60": 60, "all": 100}.items():
        for sort in ("&sort=conf", "&sort=gaps", ""):
            page = open_with(browser, base, f"&conf={value}{sort}")
            ids = view(page)
            assert ids and all((rank[i] + 1) / n3 <= pct / 100 for i in ids), (value, sort)
            want = sum(1 for i in level3 if (rank[i] + 1) / n3 <= pct / 100)
            assert page.inner_text("#tab3 b") == f"{want:,}"  # the tab's count is the filter's
            page.close()


def test_the_default_is_top_5_percent_with_confidence_and_gaps_blended(browser, site):
    base, pts = site
    n3, rank, band = ranks(base, pts)
    page = open_with(browser, base, "")
    assert page.input_value("#ptop") == "5" and page.input_value("#pw-conf") == "40"
    assert page.input_value("#pw-gap") == "100" and page.input_value("#pw-risk") == "60"
    assert page.inner_text("#sortb").strip().startswith("Sort: Blitz the gap")
    assert all(band(i) <= 1 for i in view(page))
    assert page.evaluate("location.hash") == "#lvl=3"  # a default link stays as it is
    assert page.locator("#preset").is_hidden()
    assert page.errors == []


def test_the_top_slider_changes_the_count_and_the_hash(browser, site):
    base, _ = site
    page = open_with(browser, base, "")
    before = page.inner_text("#tab3 b")
    page.click("#sortb")
    page.focus("#ptop")
    for _ in range(20):
        page.keyboard.press("ArrowRight")
    page.wait_for_function("location.hash.includes('conf=25')")
    page.wait_for_function(f"document.querySelector('#tab3 b').textContent !== '{before}'")
    assert page.is_visible("#preset")
    page.click("#preset")  # back to the defaults
    page.wait_for_function("location.hash === '#lvl=3'")
    page.wait_for_function(f"document.querySelector('#tab3 b').textContent === '{before}'")
    assert page.input_value("#ptop") == "5"
    assert page.errors == []


def test_the_gap_badge_applies_the_ceiling_on_every_level(browser, site):
    base, _ = site
    page = open_with(browser, base, "")
    page.wait_for_selector("#grid .card button.gap", state="attached")
    page.locator(
        "#grid .card:has(button.gap) .ph"
    ).first.click()  # the badges show in the compare panel
    badge = page.locator("#cpdet button.gap")
    days = int(re.search(r"(\d+)/30 days", badge.inner_text()).group(1))
    badge.click()
    page.wait_for_function(f"location.hash.includes('gap=0-{days}')")
    page.wait_for_function(
        f"document.getElementById('cap').textContent.includes('survey days 0-{days}')"
    )
    page.wait_for_selector("#grid .card")
    texts = page.locator("#grid .card button.gap").all_inner_texts()
    got = [int(re.search(r"(\d+)/30 days", t).group(1)) for t in texts]
    assert got and max(got) <= days and page.locator("#grid .card").count() >= len(got)
    page.click("#tab1")  # the ceiling holds on the other levels too
    page.wait_for_selector("#grid .card")
    assert f"gap=0-{days}" in page.evaluate("location.hash")
    page.click("#sortb")
    assert page.is_visible("#pgl") and page.is_hidden("#ptop")  # Best x% needs the level 3 rank
    assert page.errors == []


def test_the_confidence_badge_keeps_its_band(browser, site):
    base, _ = site
    page = open_with(browser, base, "&conf=25")
    page.locator("#grid .card:has(button.conf) .ph").first.click()
    badge = page.locator("#cpdet button.conf")
    n = badge.inner_text().removeprefix("Best ").removesuffix("%")
    badge.click()
    if n == "5":
        page.wait_for_function("!location.hash.includes('conf=')")
    else:
        page.wait_for_function(f"location.hash.includes('conf={n}')")
    assert page.errors == []


def test_blitz_gaps_order_every_level_not_only_level_3(browser, site):
    base, _ = site
    page = open_level_3(browser, base, "#lvl=1&pri=gap:3")
    settle(page)
    page.wait_for_selector("#grid .card")
    ids = page.evaluate("__identify.view()")[1]
    tiers = [page.evaluate(f"__identify.gap({i})") for i in ids]
    assert tiers[0] == 2 and tiers == sorted(tiers, reverse=True)
    page.close()
    page = open_level_3(browser, base, "#lvl=1&pri=conf:3")  # by confidence alone it is not
    settle(page)
    page.wait_for_selector("#grid .card")
    ids = page.evaluate("__identify.view()")[1]
    tiers = [page.evaluate(f"__identify.gap({i})") for i in ids]
    assert tiers != sorted(tiers, reverse=True)
    assert page.errors == []


def test_the_badge_names_the_gap_and_links_to_the_cell(browser, site):
    base, _ = site
    page = open_level_3(browser, base)
    page.wait_for_selector("#grid .card .gap", state="attached")
    seen = {}
    for card in page.locator("#grid .card").all():
        tier = page.evaluate(f"__identify.gap({card.get_attribute('data-id')})")
        badge = card.locator(".gap")
        assert badge.count() == (1 if tier else 0)  # nothing on a lit cell
        if tier:
            seen[tier] = badge.inner_text()
            href = card.locator("a.gapx").get_attribute("href")
            assert re.match(
                r"https://pollocklab\.github\.io/where-to-blitz/\?at=4\d\.\d+,-12\d\.\d+&", href
            )
            assert "&res=25000&g=" in href and href.endswith("&goal=cl")
            assert badge.get_attribute("data-more") == href  # its explanation opens the same cell
    assert seen == {2: "4/30 days", 1: "22/30 days"}  # compact, one line
    big = page.locator("#grid .card .gap", has_text="4/30 days").first
    label = big.get_attribute("aria-label")
    assert "Survey days: 4 of 30 observer-days in this 25 km cell" in label
    assert big.evaluate("e => getComputedStyle(e).whiteSpace") == "nowrap"
    cell = big.get_attribute("data-more")
    ib.panel(page, page.locator("#grid .card", has_text="4/30 days").first)
    page.locator("#cpdet .gap").hover()
    page.wait_for_selector("#explain-pop .xmore", state="visible")
    assert page.get_attribute("#explain-pop .xmore", "href") == cell
    assert page.inner_text("#explain-pop .xmore") == "Open the where-to-blitz map"
    assert page.locator("#grid .card .conf", has_text="Best").count() >= 1
    assert page.errors == []


def test_the_choices_are_kept_in_the_hash_and_survive_a_reload(browser, site):
    base, _ = site
    page = open_with(browser, base, "")
    page.click("#sortb")
    slide(page, "#pw-conf", 100)
    slide(page, "#pw-gap", 0)
    slide(page, "#pw-risk", 60)
    page.select_option("#pbase", "old")
    hash_ = page.evaluate("location.hash")
    assert "pri=conf:100,risk:60" in hash_ and "base=old" in hash_
    page.reload()
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    assert [page.input_value(f"#pw-{k}") for k in ("conf", "gap", "risk")] == ["100", "0", "60"]
    assert page.input_value("#pbase") == "old"
    page.click("#tab1")  # at risk is a level 3 matter
    assert page.locator("#pw-risk").evaluate("e => e.closest('.pw').hidden")
    assert page.errors == []


def test_without_the_checklist_level_3_lists_by_confidence_without_errors(browser, site):
    base, pts = site
    held = []
    page = browser.new_page(viewport={"width": 600, "height": 900})
    page.route("**/pool-levels-looks.*", lambda r: held.append(r))  # the suggestions arrive last
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    stub_checklist(page, True)
    page.goto(f"{base}/identify.html#lvl=3&conf=all&pri=gap:100,risk:60,conf:40")  # no variety
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    page.wait_for_function("document.getElementById('psum').textContent.includes('did not')")
    rank = dict(zip(pts["id"].tolist(), rank_plane(base).tolist(), strict=True))
    got = [rank[i] for i in view(page)]
    # before the suggestions load, a record's own at-risk taxon (fixture row 1003) must not lift it
    assert got == sorted(got) and page.locator("#grid .gap").count() == 0
    while not held:
        page.wait_for_timeout(50)
    held[0].continue_()
    page.wait_for_selector("#grid .card .look", state="attached")
    got = [rank[i] for i in view(page)]
    assert got == sorted(got)
    assert page.errors == []


def test_a_slider_sets_its_weight_in_the_hash_and_the_row_order_follows_on_release(browser, site):
    base, _ = site
    page = open_with(browser, base, "&pri=none")
    page.click("#sortb")
    page.eval_on_selector(
        "#pw-gap",
        "e => { e.value = 70; e.dispatchEvent(new Event('input', {bubbles: true})); }",
    )
    assert page.get_attribute("#pw-gap", "aria-valuetext") == "Survey gap 70%"
    rows = "[...document.querySelectorAll('#sorto .pw:not([hidden]) input')].map(e => e.id)"
    assert page.evaluate(rows)[0] == "pw-conf"  # a drag does not reorder the rows under the hand
    page.eval_on_selector("#pw-gap", "e => e.dispatchEvent(new Event('change', {bubbles: true}))")
    page.wait_for_function("location.hash.includes('pri=gap:70')")
    assert page.evaluate(rows)[0] == "pw-gap"  # the release sorts them, heaviest first
    page.wait_for_function("document.getElementById('sortb').textContent.includes('Custom')")
    assert page.errors == []


def test_a_preset_chip_sets_the_weights_and_is_marked(browser, site):
    base, _ = site
    page = open_with(browser, base, "")
    page.click("#sortb")
    page.click("#sorto .pchip[data-preset=quick]")
    page.wait_for_function("document.getElementById('sortb').textContent.includes('Quick wins')")
    assert [page.input_value(f"#pw-{k}") for k in ("conf", "gap", "risk")] == ["100", "0", "0"]
    assert page.get_attribute("#sorto .pchip[data-preset=quick]", "aria-pressed") == "true"
    assert page.eval_on_selector("#psum", "e => e.hidden")  # the sentence is for Custom only
    page.click("#sorto .pchip[data-preset=blitz]")
    page.wait_for_function("document.getElementById('pw-gap').value === '100'")
    assert page.input_value("#pw-gap") == "100" and page.input_value("#pw-risk") == "60"
    assert page.errors == []


ORDER = "[...document.querySelectorAll('#sorto .pw:not([hidden]) input')].map(e => e.id)"


def test_a_handle_moves_its_row_with_the_arrow_keys_and_keeps_focus(browser, site):
    base, _ = site
    page = open_with(browser, base, "&pri=conf:40,gap:100")
    page.click("#sortb")
    handle = "#sorto .pw:has(#pw-conf) .pgrip"
    assert page.get_attribute(handle, "aria-label") == "Move Level order, position 2 of 6"
    page.focus(handle)
    page.keyboard.press("ArrowUp")
    page.wait_for_function("document.getElementById('pw-conf').value === '100'")
    assert page.input_value("#pw-conf") == "100" and page.input_value("#pw-gap") == "40"
    assert page.evaluate(ORDER)[0] == "pw-conf"
    assert page.evaluate("document.activeElement.getAttribute('aria-label')") == (
        "Move Level order, position 1 of 6"
    )
    assert "Level order moved to position 1 of 6" in page.inner_text("#sorto .vh")
    assert "pri=conf:100,gap:40" in page.evaluate("location.hash")
    assert page.eval_on_selector("#psum", "e => e.textContent").startswith("Level order first")
    assert page.query_selector("#sorto .pw button[aria-label$=' up']") is None
    assert page.errors == []


def test_dragging_a_handle_reorders_the_rows_and_sets_weights_that_hold_the_order(browser, site):
    base, _ = site
    page = open_with(browser, base, "&pri=conf:40,gap:100,risk:60")
    page.click("#sortb")
    assert page.evaluate(ORDER)[:3] == ["pw-gap", "pw-risk", "pw-conf"]
    h = page.locator("#sorto .pw:has(#pw-conf) .pgrip").bounding_box()
    t = page.locator("#sorto .pw:has(#pw-gap)").bounding_box()
    page.mouse.move(h["x"] + h["width"] / 2, h["y"] + h["height"] / 2)
    page.mouse.down()
    page.mouse.move(h["x"] + 4, t["y"] + 2, steps=6)
    assert page.query_selector("#sorto .pw.pdrag") is not None
    assert page.is_visible("#sorto .pdrop")
    page.mouse.up()
    page.wait_for_function("location.hash.includes('pri=')")
    page.wait_for_function("document.querySelector('#sorto .pw input').id === 'pw-conf'")
    assert page.evaluate(ORDER)[:3] == ["pw-conf", "pw-gap", "pw-risk"]
    w = [int(page.input_value(f"#pw-{k}")) for k in ("conf", "gap", "risk")]
    assert w[0] > w[1] > w[2]
    assert page.query_selector("#sorto .pw.pdrag") is None and not page.is_visible("#sorto .pdrop")
    assert page.errors == []


def test_the_rows_fit_at_390(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 390, "height": 800})
    eb.stub_inat(page, None)
    stub_checklist(page)
    page.goto(f"{base}/identify.html#lvl=3")
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    settle(page)
    page.click("#sortb")
    assert page.eval_on_selector("#sortpop", "e => e.scrollWidth <= e.clientWidth + 1")


def test_old_pri_values_read_as_levels_and_legacy_links_keep_their_hash(browser, site):
    base, _ = site
    page = open_with(browser, base, "&pri=conf:3,gap:1")
    assert page.input_value("#pw-conf") == "100" and page.input_value("#pw-gap") == "33"
    page.close()
    page = open_with(browser, base, "&sort=conf")
    page.click("#sortb")
    assert page.evaluate("location.hash") == "#lvl=3&sort=conf"
    page.close()
    page = open_with(browser, base, "&gap=12")  # the old ceiling is the range 0-12
    page.click("#sortb")
    assert page.input_value("#pgh") == "12" and page.input_value("#pgl") == "0"
    assert page.errors == []


def test_the_labelled_terms_open_a_toggletip_on_click_and_on_keyboard(browser, site):
    base, _ = site
    page = open_with(browser, base, "")
    page.click("#sortb")
    for term, text in (
        ("Level order", "How strongly the record fits"),
        ("Survey gap", "observer-days"),
    ):
        trigger = page.locator("#sorto [data-explain]", has_text=term).first
        trigger.click()
        assert page.is_visible("#explain-pop") and text in page.inner_text("#explain-pop")
        page.keyboard.press("Escape")
        assert page.is_hidden("#explain-pop")
        trigger.focus()
        page.keyboard.press("Enter")
        assert page.is_visible("#explain-pop")
        page.keyboard.press("Escape")
    assert page.errors == []


def test_no_control_wraps_or_overflows_at_375(browser, site):
    base, _ = site
    for hash_ in ("", "&pri=gap:100,risk:60,conf:40"):
        page = browser.new_page(viewport={"width": 375, "height": 800})
        page.errors = []
        eb.stub_inat(page, None)
        stub_checklist(page)
        page.goto(f"{base}/identify.html#lvl=3{hash_}")
        page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
        settle(page)
        page.click("#sortb")
        bad = page.evaluate(
            "() => { const p = document.getElementById('sortpop'), out = [];"
            " p.querySelectorAll('.pw, .pchip, .prow2, #pfoot, .pdual').forEach(e => {"
            "  const r = e.getBoundingClientRect();"
            "  if (e.scrollWidth > e.clientWidth + 1 || r.right > innerWidth + 1)"
            "   out.push(e.className); });"
            " p.querySelectorAll('.pw label, .pw span[data-explain], .pchip').forEach(e => {"
            "  if (e.getBoundingClientRect().height > 44) out.push('wrap ' + e.textContent); });"
            " if (p.scrollWidth > p.clientWidth + 1) out.push('sheet');"
            " return out; }"
        )
        assert bad == [], bad
        page.close()


def test_a_high_survey_gap_score_means_few_observer_days(browser, site):
    base, _ = site
    page = open_level_3(browser, base, "#lvl=1&pri=gap:100")  # the continuous path
    settle(page)
    page.wait_for_selector("#grid .card")
    ids = page.evaluate("__identify.view()")[1]
    tiers = [page.evaluate(f"__identify.gap({i})") for i in ids]  # 2 under 15 days, 0 at 30 or more
    assert tiers[0] == 2 and tiers == sorted(tiers, reverse=True)  # fewest days first, not most
    assert page.errors == []


def test_the_default_order_is_the_blitz_the_gap_preset(browser, site):
    base, _ = site
    page = open_with(browser, base, "")
    default = view(page)
    page.close()
    page = open_with(browser, base, "&pri=gap:100,risk:60,conf:40,vary:40")
    assert len(default) > 3 and view(page) == default
    assert page.inner_text("#sortb").strip().startswith("Sort: Blitz the gap")


def test_without_the_suggestions_at_risk_ranks_by_the_records_own_taxon(browser, site):
    base, pts = site
    page = browser.new_page(viewport={"width": 600, "height": 900})
    page.route("**/pool-levels-looks.*", lambda r: r.abort())
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    stub_checklist(page, True)
    page.goto(f"{base}/identify.html#lvl=3&conf=all")
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    rank = dict(zip(pts["id"].tolist(), rank_plane(base).tolist(), strict=True))
    # the failed file still settles: fixture taxon 1003's records rise above confidence order
    page.wait_for_function("(() => { const v = __identify.view()[3]; return v.length > 1; })()")
    page.wait_for_timeout(300)
    got = [rank[i] for i in view(page)]
    assert got != sorted(got)
    assert page.errors == []


IDS = {"Bombus a": 951, "Bombus b": 952, "Apis c": 953}


def open_genus(browser, base, hash_, listed):
    """Level 3 with the suggestions in the taxa table (the page reads a species' listing there) and
    only `listed` (taxon ids) at risk; every POST is blocked, nothing reaches iNaturalist."""
    page = browser.new_page(viewport={"width": 600, "height": 900})
    page.errors, page.posts = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    stub_checklist(page)

    def taxa(route):
        res = route.fetch()
        rows = json.loads(gzip.decompress(res.body()))
        for name, i in IDS.items():
            rows.append([name, "", i, *rows[0][3:]])
        route.fulfill(response=res, body=gzip.compress(json.dumps(rows).encode()))

    def meta(route):
        res = route.fetch()
        route.fulfill(response=res, json={**res.json(), "value": [[i, 1, 5] for i in listed]})

    def post(route):
        page.posts.append(route.request.url)
        route.abort()

    page.route("**/pool-taxa*.bin", taxa)
    page.route("**/map-meta.json", meta)
    page.route(lambda u: True, lambda r: post(r) if r.request.method == "POST" else r.fallback())
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    settle(page)
    page.wait_for_selector("#grid .card .why", state="attached")
    return page


CARDS = """[...document.querySelectorAll('#grid .card')].map(
    c => [c.querySelector('.look i').textContent, !!c.querySelector('.maybe')])"""


def test_at_risk_on_level_3_ranks_a_group_by_the_expected_value_of_its_matches(browser, site):
    base, pts = site
    # Bombus a (listed) is the runner-up of Apis c records: only they have a likely species at risk,
    # which the suggestion alone would miss
    page = open_genus(browser, base, "#lvl=3&conf=all&pri=risk:100", [951])
    page.wait_for_selector("#grid .card .maybe", state="attached")
    cards = page.evaluate(CARDS)
    kinds = [k for k, _ in cards]
    assert set(kinds) == {"Apis c", "Bombus b"}
    assert kinds == sorted(
        kinds, key=lambda k: k != "Apis c"
    )  # a stable sort: the Apis c cards lead
    assert all(m == (k == "Apis c") for k, m in cards)
    assert page.get_attribute("#grid .maybe", "title") == (
        "A close match for this record is listed at risk"
    )
    assert page.inner_text("#grid .maybe") == "possibly at risk"
    # the confidence order alone does not put them first
    off = open_genus(browser, base, "#lvl=3&conf=all&pri=conf:100", [951])
    assert [k for k, _ in off.evaluate(CARDS)] != kinds
    assert page.posts == off.posts == [] and page.errors == []


def test_a_listed_suggestion_outranks_a_listed_runner_up(browser, site):
    base, _ = site
    page = open_genus(browser, base, "#lvl=3&conf=all&pri=risk:100", [953])
    # the first cards are in confidence order until the suggestions land
    page.wait_for_function(f"(k => k.join() === [...k].sort().join())({CARDS}.map(c => c[0]))")
    cards = page.evaluate(CARDS)
    kinds = [k for k, _ in cards]
    # (1 - w) x v for the suggestion, w x v for the runner-up, w under 0.5: Apis c leads Bombus b
    assert kinds == sorted(kinds, key=lambda k: k != "Apis c") and set(kinds) == set(IDS) - {
        "Bombus a"
    }
    assert all(m for _, m in cards) and page.errors == []


def test_a_level_1_records_at_risk_view_ignores_the_risk_weight(browser, site):
    base, _ = site
    views = []
    for pri in ("risk:100", "risk:5"):
        page = open_genus(browser, base, f"#lvl=3&conf=all&pri={pri}", [951, 1003])
        # mix=off: the two pages are two visitors, each with its own order of the top cards
        page.goto(f"{base}/identify.html#lvl=1&risk=1&mix=off&pri={pri}")
        page.reload()
        page.wait_for_function(eb.POOL + " && __identify.view()[1].length > 0")
        views.append(page.evaluate("__identify.view()[1]"))
    assert views[0] == views[1]


def test_the_most_varied_preset_orders_the_cards_by_their_varied_place(browser, site):
    base, pts = site
    place = dict(zip(pts["id"].tolist(), pts["varied"].tolist(), strict=True))
    page = open_with(browser, base, "")
    page.click("#sortb")
    page.click(".pchip[data-preset=varied]")
    page.wait_for_function("location.hash.includes('base=var')")
    for _ in range(2):  # the preset, then the same link opened cold
        page.wait_for_function(
            "document.getElementById('sortb').textContent.includes('Most varied')"
        )
        page.wait_for_function(
            "p=>{var v=__identify.view()[3].map(i=>p[i]);"
            "return v.length>3&&v.every((x,k)=>!k||v[k-1]<=x)}",
            arg={str(k): v for k, v in place.items()},
        )
        page.reload()
        page.wait_for_function(eb.POOL + " && __identify.ids().length > 0")
    page.click("#sortb")
    assert page.input_value("#pbase") == "var"
    page.select_option("#pbase", "old")
    assert "base=old" in page.evaluate("location.hash")
    assert page.errors == []
    page.close()


def test_the_variety_weight_alone_orders_the_cards_by_their_varied_place(browser, site):
    base, pts = site
    place = dict(zip(pts["id"].tolist(), pts["varied"].tolist(), strict=True))
    page = open_with(browser, base, "&pri=vary:100")
    page.wait_for_function(
        "p=>{var v=__identify.view()[3].map(i=>p[i]);"
        "return v.length>3&&v.every((x,k)=>!k||v[k-1]<=x)}",
        arg={str(k): v for k, v in place.items()},
    )
    page.click("#sortb")
    assert page.is_visible("#pw-vary") and page.input_value("#pw-vary") == "100"
    assert page.errors == []


def test_the_rarity_weight_alone_orders_the_cards_by_their_rarity(browser, site):
    base, pts = site
    rare = dict(zip(pts["id"].tolist(), pts["rare"].tolist(), strict=True))
    page = open_with(browser, base, "&pri=rare:100")
    page.wait_for_function(
        "p=>{var v=__identify.view()[3].map(i=>p[i]);"
        "return v.length>3&&v.every((x,k)=>!k||v[k-1]>=x)}",
        arg={str(k): v for k, v in rare.items()},
    )
    page.click("#sortb")
    assert page.is_visible("#pw-rare") and page.input_value("#pw-rare") == "100"
    assert page.errors == []


def test_mix_the_top_cards_is_on_by_default_kept_in_the_hash_and_hidden_under_an_exact_order(
    browser, site
):
    base, _ = site
    page = open_with(browser, base, "")
    box = page.locator("#pmix")
    assert box.is_checked() and "mix=" not in page.url
    assert page.get_attribute("#pmix", "aria-describedby") == "pmixn"
    box.evaluate("b => b.click()")
    page.wait_for_function("location.hash.includes('mix=off')")
    page.reload()
    page.wait_for_function(eb.POOL + " && document.querySelector('#pmix')")
    assert not page.locator("#pmix").is_checked() and "mix=off" in page.url
    page.evaluate("document.querySelector('#preset').click()")
    page.wait_for_function("!location.hash.includes('mix=')")
    assert page.locator("#pmix").is_checked()
    for exact in ("&pri=none", "&base=old"):  # an exact order: nothing to mix
        page = open_with(browser, base, exact)
        assert page.evaluate("document.querySelector('.pmix').hidden && pmixn.hidden")
    assert page.errors == []


def test_the_first_lists_hold_the_default_order_the_page_builds(browser, tmp_path):
    """Built with the survey days, the first lists are the loaded page's before anyone's mix."""
    ids = np.random.default_rng(1).choice(2**32 - 2, ib.N, replace=False) + 1
    score = np.random.default_rng(2).normal(size=ib.N).astype("float32")
    server, _ = ib.serve(tmp_path, ib.pool_frame(ids), score)
    plain = fb.first_lists(f"http://127.0.0.1:{server.server_port}")
    pool_levels.build(tmp_path, parquet=tmp_path / "identify.parquet", get=checklist)
    page_identify.build(tmp_path)
    base = f"http://127.0.0.1:{server.server_port}"
    first = fb.first_lists(base)
    for hash_ in ("", "groups=Aves"):
        page = browser.new_page()
        eb.stub_inat(page, None)
        stub_checklist(page)
        page.goto(f"{base}/identify.html#{hash_}&mix=off&lvl=1")
        page.wait_for_function(eb.POOL)
        page.wait_for_load_state("networkidle")
        settle(page)
        view = page.evaluate("__identify.view()")
        rows, old = ([[r[0] for r in v] for v in f[hash_]["rows"]] for f in (first, plain))
        assert rows[1] == view[1][:200] and rows[1] != old[1]  # the gaps move cards
        # Might be wrong is the lists of its kinds, one after another
        assert view[5] == [i for k, _ in page_identify.KINDS for i in rows[k]]
        page.close()
    server.shutdown()


def test_the_first_lists_build_without_the_checklist(tmp_path, capsys):
    ids = np.random.default_rng(1).choice(2**32 - 2, ib.N, replace=False) + 1
    server, _ = ib.serve(tmp_path, ib.pool_frame(ids), np.zeros(ib.N, "float32"))
    server.shutdown()
    before = site_files.path(tmp_path, "first").read_bytes()

    def down(url):
        raise OSError("down")

    pool_levels.build(tmp_path, parquet=tmp_path / "identify.parquet", get=down)
    assert site_files.path(tmp_path, "first").read_bytes() == before
    assert "no survey gaps" in capsys.readouterr().err
