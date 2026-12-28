"""Identify's level 3 flow in Chromium: one reused iNaturalist tab, the name copied on Identify,
the Opened mark and the next card's focus, and the j, k, i, Enter and c keys. window.open and the
clipboard are stubbed; iNaturalist is stubbed."""

from urllib.parse import parse_qs, urlparse

import numpy as np
import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from .embeddings_fixture import pool_frame
from .identify_sheets import close, reveal

browser = eb.browser
site = ib.site

STUBS = """
window.OPENED = []; window.COPIED = [];
window.open = (u, n, f) => (OPENED.push([u, n, f]), {focus() {}});
Object.defineProperty(navigator, 'clipboard',
  {value: {writeText: t => (COPIED.push(t), Promise.resolve())}});
"""


def level_3(browser, base, hash_="#lvl=3"):
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.add_init_script(STUBS)
    eb.stub_inat(page, None)
    page.route("https://pollocklab.github.io/**", lambda r: r.abort())  # no gap data needed here
    page.goto(f"{base}/identify.html{hash_}")
    page.wait_for_selector("#grid .card .copy", state="attached")
    page.wait_for_function(eb.POOL)  # the panel needs the records, not the first cards
    page.wait_for_function(  # and the look-alikes, which settle level 3's order
        "__identify.level() !== 3 || __identify.looked() && [...document.querySelectorAll("
        "'#grid .card')].every((c, i) => +c.dataset.id === __identify.view()[3][i])"
    )
    return page


def test_identify_copies_the_name_and_opens_the_one_named_popup(browser, site):
    base, _ = site
    page = level_3(browser, base)
    first, second = page.locator("#grid .card").nth(0), page.locator("#grid .card").nth(1)
    name = first.locator(".look i").inner_text()
    href = first.locator("a.btn").get_attribute("href")
    assert first.locator("a.btn").get_attribute("target") == "wtid-inat"
    assert second.locator("a.btn").get_attribute("target") == "wtid-inat"
    ib.panel(page, first)
    page.locator("#cpo").click()  # Identify opens the card's link and moves to the next card
    page.locator("#cpo").click()
    opened = page.evaluate("OPENED")
    assert [o[1] for o in opened] == ["wtid-inat", "wtid-inat"] and opened[0][0].endswith(
        href[-20:]
    )
    assert [o[2] for o in opened] == [None, None]  # a tab: no window features
    assert page.evaluate("COPIED")[0] == name
    page.locator("#cpk").click()
    page.locator("#cpanel .cpwhen").click()  # the observation link shares the window
    assert page.evaluate("OPENED")[-1][1] == "wtid-inat"
    assert page.errors == []


def test_identify_marks_the_card_opened_once(browser, site):
    base, _ = site
    page = level_3(browser, base)
    cards = page.locator("#grid .card")
    assert cards.nth(0).locator(".opened").count() == 0
    ib.panel(page, cards.nth(0))
    page.locator("#cpo").click()
    assert cards.nth(0).locator(".opened").inner_text() == "Opened"
    page.locator("#cpk").click()
    page.locator("#cpo").click()
    assert cards.nth(0).locator(".opened").count() == 1  # marked once
    assert page.errors == []


def test_the_keys_move_open_and_copy_and_the_hint_shows_on_level_3_only(browser, site):
    base, _ = site
    page = level_3(browser, base)
    ids = page.evaluate("[...document.querySelectorAll('#grid .card')].map(c => c.dataset.id)")
    focused = "document.activeElement.dataset.id"
    reveal(page, "#hint summary")
    page.click("#hint summary")  # the keys sit in the notes line
    assert page.locator("#keys").is_visible()
    close(page)
    page.keyboard.press("j")
    assert page.evaluate(focused) == ids[0]
    page.keyboard.press("j")
    assert page.evaluate(focused) == ids[1]
    page.keyboard.press("k")
    assert page.evaluate(focused) == ids[0]
    page.keyboard.press("c")
    assert len(page.evaluate("COPIED")) == 1 and page.evaluate("OPENED") == []
    page.keyboard.press("i")
    assert len(page.evaluate("OPENED")) == 1 and page.evaluate(focused) == ids[1]
    page.keyboard.press("i")
    assert len(page.evaluate("OPENED")) == 2 and page.evaluate(focused) == ids[2]
    page.click("#bwhat")
    page.focus("#q")  # a form field keeps its keys
    page.keyboard.press("j")
    assert page.evaluate("document.activeElement.id") == "q"
    page.keyboard.press("Escape")  # clears the typed j
    close(page)
    page.click("#tab1")
    assert page.locator("#keys").is_hidden()
    assert page.errors == []


def test_enter_on_a_card_opens_the_panel_and_i_still_identifies(browser, site):
    base, _ = site
    page = level_3(browser, base)
    posts = []
    page.route(
        "**/*", lambda r: r.abort() if r.request.method == "POST" else r.fallback()
    )  # never submit
    page.on("request", lambda r: r.method == "POST" and posts.append(r.url))
    page.keyboard.press("j")
    page.keyboard.press("Enter")
    page.wait_for_selector("#cpanel:visible")
    assert page.evaluate("OPENED") == []
    close(page)
    page.locator("#grid .card").nth(0).focus()
    page.keyboard.press("i")
    assert len(page.evaluate("OPENED")) == 1 and page.locator("#cpanel:visible").count() == 0
    assert posts == [] and page.errors == []


def stub_taxa(page):
    """Each taxon has two photos; people confuse each species with taxa 901 to 906; a name
    search finds a taxon of that name, 950 and up."""
    found = []

    def api(route):
        path = route.request.url.split("/v1/", 1)[1]
        if path.startswith("taxa?"):
            name = parse_qs(urlparse(route.request.url).query)["q"][0]
            found.extend([name] if name not in found else [])
            body = {"results": [{"id": 950 + found.index(name), "name": name, "taxon_photos": []}]}
        elif path.startswith("identifications/similar_species"):
            body = {
                "results": [
                    {"count": 5, "taxon": {"id": t, "name": f"Sim {t}"}} for t in range(901, 907)
                ]
            }
        else:
            ids = [int(i) for i in path.split("?")[0].split("/")[1].split(",")]
            photo = {
                "url": "https://static.inaturalist.org/photos/1/square.jpg",
                "attribution": "(c) x",
            }
            body = {
                "results": [
                    {
                        "id": i,
                        "name": found[i - 950] if 950 <= i < 950 + len(found) else f"Taxon {i}",
                        "wikipedia_summary": f"<b>Taxon {i}</b> is a bee. It flies."
                        if i != 902
                        else "A " + "very " * 40 + "long one. More.",
                        "default_photo": {"square_url": photo["url"]},
                        "taxon_photos": [{"photo": photo}, {"photo": photo}],
                    }
                    for i in ids
                ]
            }
        route.fulfill(json=body, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/taxa/**", api)
    page.route("https://api.inaturalist.org/v1/taxa?*", api)
    page.route("https://api.inaturalist.org/v1/identifications/similar_species*", api)


def test_the_compare_panel_shows_photos_and_works_from_the_keys(browser, site):
    base, _ = site
    page = level_3(browser, base)
    stub_taxa(page)
    cards = page.locator("#grid .card")
    ids = page.evaluate("[...document.querySelectorAll('#grid .card')].map(c => c.dataset.id)")
    name = cards.nth(0).locator(".look i").inner_text()
    cards.nth(0).locator(".title").click()
    panel = page.locator("#cpanel")
    assert panel.is_visible() and panel.get_attribute("role") == "dialog"
    assert page.evaluate("document.activeElement.id") == "cpanel"
    assert name in panel.locator("#cphead").inner_text()
    assert "/large." in panel.locator(".cpbig").get_attribute("src")
    page.wait_for_selector(
        "#cprefs .cpref"
    )  # the suggestion is not in the taxa table: iNaturalist finds it by its name
    assert name in panel.locator(".cpref h3").first.inner_text()
    why = cards.nth(0).locator(".why").inner_text()
    assert why.startswith("vs ") and panel.locator("#cpwhy").inner_text() == why
    rival = why[3:].split(",")[0]
    h = panel.locator(".cpref h3").all_inner_texts()
    assert h[1:] == [f"Runner-up {rival}"] + [f"Confused with Taxon {t}" for t in range(901, 905)]
    said = panel.locator(".cpref .cpsrc").all_inner_texts()
    people = "People gave both names on 5 observations in Canada"
    assert said == ["Picked by the photo model"] * 2 + [people] * 4
    page.keyboard.press("c")
    assert page.evaluate("COPIED")[-1] == name
    page.keyboard.press("s")  # skipped, on to the next
    assert cards.nth(0).locator(".opened").inner_text() == "Skipped"
    assert panel.locator("#cpat").inner_text().startswith("2 of")
    page.keyboard.press("u")  # undone: back on the first, unmarked
    assert cards.nth(0).locator(".opened").count() == 0
    assert panel.locator("#cpat").inner_text().startswith("1 of")
    page.keyboard.press("u")  # one step only
    assert panel.locator("#cpat").inner_text().startswith("1 of")
    page.keyboard.press("s")
    second = cards.nth(1).locator(".look i").inner_text()
    before = panel.locator("#cpo").bounding_box()
    page.keyboard.press("Enter")  # copies, opens in the one tab, marked, on to the next
    assert page.evaluate("OPENED")[-1][1] == "wtid-inat" and page.evaluate("COPIED")[-1] == second
    page.wait_for_function("document.getElementById('cpt').textContent.length > 0")
    assert panel.locator("#cpt").inner_text() == f"Copied {second}, paste in iNat"
    assert panel.locator("#cpo").bounding_box() == before  # the toast does not move Identify
    assert cards.nth(1).locator(".opened").inner_text() == "Opened"
    assert panel.locator("#cpat").inner_text().startswith("3 of")
    page.keyboard.press("k")
    assert panel.locator("#cpat").inner_text().startswith("2 of")
    page.keyboard.press("Escape")
    assert not panel.is_visible() and page.evaluate("document.activeElement.dataset.id") == ids[1]
    assert page.errors == []


def test_the_compare_panel_fits_a_phone_with_the_species_and_four_look_alikes(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 360, "height": 740})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.add_init_script(STUBS)
    eb.stub_inat(page, None)
    stub_taxa(page)
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_function(eb.POOL)  # the panel needs the full records
    page.locator("#grid .card .title").first.click()
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length === 5")
    h = page.locator("#cprefs .cpref h3").all_inner_texts()
    assert h[0].startswith("Label") and h[1:] == [
        "Confused with Taxon 901",
        "Confused with Taxon 902",
        "Confused with Taxon 903",
        "Confused with Taxon 904",
    ]  # the whole record
    said = page.locator("#cprefs .cpsrc").all_inner_texts()  # none on the label's own row
    assert said == ["People gave both names on 5 observations in Canada"] * 4
    assert page.locator("#cprefs .cpref").first.locator("img").count() == 2
    sums = page.locator("#cprefs .cpref .cpsum")
    assert sums.nth(1).inner_text() == "Taxon 901 is a bee."  # HTML stripped, first sentence
    assert len(sums.nth(2).inner_text()) <= 140 and sums.nth(2).inner_text().endswith(" very…")
    assert sums.nth(2).get_attribute("title").endswith("long one. More.")
    assert "/medium." in page.locator("#cprefs img").first.get_attribute("src")
    big = page.locator("#cpanel .cpbig")
    big.wait_for()
    assert (
        big.evaluate("e => getComputedStyle(e).maxHeight") == f"{0.32 * 740:g}px"
    )  # room for the refs
    box = page.locator("#cpanel").bounding_box()
    assert box["x"] == 0 and box["width"] == 360
    assert page.evaluate("document.querySelector('#cpanel').scrollWidth <= 360")
    assert page.errors == []


@pytest.mark.parametrize(
    "hash_, first, said",
    [("#lvl=6", "Label", []), ("#lvl=5", "Look-alike", ["Picked by the photo model"])],
)
def test_only_a_look_alike_is_called_the_models_pick(browser, site, hash_, first, said):
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    stub_taxa(page)
    page.goto(f"{site[0]}/identify.html{hash_}")
    page.wait_for_function(eb.POOL)
    card = page.locator("#grid .card")  # level 0 has no look-alike; level 5 lists some without one
    card = (
        card.and_(page.locator('[data-lv="0"]')) if not said else card.filter(has_text="Looks more")
    )
    card.first.locator(".title").click()
    row = page.locator("#cprefs .cpref").first
    row.wait_for()
    assert row.locator("h3").inner_text().startswith(first)
    assert row.locator(".cpsrc").all_inner_texts() == said
    assert page.errors == []


def test_a_runner_up_people_confuse_too_has_both_sources_on_one_row(browser, tmp_path, monkeypatch):
    names = ["Taxon 0", "Taxon 1", "Taxon 2"]  # in the taxa table, so with taxon ids 1000 to 1002
    monkeypatch.setattr(ib, "LOOKS", names)
    ids = np.arange(1, 211)
    server, _ = ib.serve(tmp_path, pool_frame(ids), np.linspace(0, 1, 210, dtype="float32"))
    page = level_3(browser, f"http://127.0.0.1:{server.server_port}")

    def api(route):
        path = route.request.url.split("/v1/", 1)[1]
        asked = path.split("?")[0].split("/")[1].split(",") if path.startswith("taxa/") else []
        taxa = [{"id": int(i), "name": f"Taxon {int(i) - 1000}"} for i in asked]
        both = [{"count": 7, "taxon": {"id": 1000 + k, "name": n}} for k, n in enumerate(names)]
        route.fulfill(json={"results": taxa or both}, headers={"access-control-allow-origin": "*"})

    page.route("https://api.inaturalist.org/v1/taxa/**", api)
    page.route("https://api.inaturalist.org/v1/identifications/similar_species*", api)
    page.locator("#grid .card .title").first.click()
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length === 3")
    said = [r.locator(".cpsrc").all_inner_texts() for r in page.locator("#cprefs .cpref").all()]
    model, people = (
        "Picked by the photo model",
        "People gave both names on 7 observations in Canada",
    )
    assert said == [[model], [model, people], [people]]
    assert page.errors == []
    server.shutdown()


def test_the_panel_asks_for_its_observation_when_the_cards_have_not_got_it(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.add_init_script(STUBS)
    eb.stub_inat(page, None)
    stub_taxa(page)
    held, clicked = [], []

    def hold(route):  # the cards' requests hang; the panel's own goes through
        if clicked:
            route.fallback()
        else:
            held.append(route)

    page.route("https://api.inaturalist.org/v1/observations*", hold)
    page.goto(f"{base}/identify.html#lvl=3")
    page.wait_for_selector("#grid .card .copy", state="attached")
    assert page.locator("#grid .card .ph img").count() == 0 and held
    page.wait_for_function(eb.POOL)  # the records stop waiting for a silent iNaturalist
    assert page.locator("#grid .card .ph img").count() == 0
    clicked.append(1)
    page.locator("#grid .card .title").first.click()
    page.wait_for_selector("#cpobs .cpbig")
    assert "Vancouver" in page.inner_text("#cpobs .cpwhen")
    like = page.locator("#cpobs .cplike")
    assert like.all_inner_texts() == ["More like this", "Confirmed look-alikes"]
    assert like.first.get_attribute("href").startswith("search.html#id=1")
    assert "&show=confirmed" in like.last.get_attribute(
        "href"
    )  # the page may append carried params
    assert like.last.get_attribute("target") == "_blank"
    assert page.errors == []


def test_canadas_panel_links_the_photo_search_but_no_confirmed_photos(browser, site):
    base, _ = site

    def canada(route):
        r = route.fetch()
        assert '"bc": true' in r.text()
        route.fulfill(response=r, body=r.text().replace('"bc": true', '"bc": false'))

    page = browser.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.route("**/identify.html*", canada)
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_selector("#grid .card .ph img")
    page.locator("#grid .card .title").first.click()
    page.wait_for_selector("#cpobs .cplike")
    assert page.locator("#cpobs .cplike").all_inner_texts() == ["More like this"]
    assert page.errors == []


def test_the_why_line_names_the_runner_up_and_the_margin_in_words(browser, site):
    base, _ = site
    page = level_3(browser, base)
    page.wait_for_selector("#grid .card .why", state="attached")
    lines = page.locator("#grid .card .why")
    words = {t.split(", ")[-1] for t in lines.all_inner_texts()}
    assert words <= {"close call", "fair margin", "clear margin"} and len(words) > 1
    assert "Margin 0.0" in lines.first.get_attribute("title")
    assert page.locator("#grid .card .why").count() == page.locator("#grid .card .copy").count()
    page.click("#tab1")
    page.wait_for_function("__identify.level() === 1")
    assert page.locator("#grid .card .why").count() == 0
    assert page.errors == []


def test_a_photo_that_fails_leaves_a_blank_box_not_its_alt_text(browser, site):
    base, _ = site
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.route("https://static.inaturalist.org/**", lambda r: r.fulfill(status=404))
    page.goto(f"{base}/identify.html#lvl=3")
    page.wait_for_selector("#grid .card .look", state="attached")  # the cards are drawn for good
    page.wait_for_function(
        "(l => l.length && l.every(i => !i.hasAttribute('src')))"
        "([...document.querySelectorAll('#grid .card .ph img')].slice(0, 2))"
    )
    # a late redraw (the look-alikes landing) can swap the card, so wait for its photo to fail too
    page.wait_for_function(
        "(i => !!i && getComputedStyle(i).visibility === 'hidden')"
        "(document.querySelector('#grid .card .ph img'))"
    )
    assert page.errors == []


def test_one_help_button_shows_the_keys_on_hover_and_opens_the_help_sheet_on_click(browser, site):
    base, _ = site
    page = level_3(browser, base)
    assert page.locator("#tip, #keys1").count() == 0  # no banner, no second "?"
    help_ = page.locator("#helpb")
    assert help_.is_visible() and page.locator(".rline .qchip[aria-haspopup]").count() == 1
    help_.hover()
    pop = page.locator("#explain-pop")
    pop.wait_for(state="visible")
    assert "u undoes" in pop.inner_text()
    page.keyboard.press("Escape")
    assert pop.is_hidden()
    help_.click()
    assert page.locator("#help").is_visible()
    assert page.errors == []


def test_a_touch_device_taps_a_card_without_a_keys_banner(browser, site):
    base, _ = site
    ctx = browser.new_context(
        has_touch=True, is_mobile=True, viewport={"width": 400, "height": 800}
    )
    page = ctx.new_page()
    eb.stub_inat(page, None)
    page.goto(f"{base}/identify.html#lvl=3")
    page.wait_for_selector("#grid .card")
    page.locator("#grid .card .title").first.click()
    assert page.locator("#cpo").inner_text() == "Identify on iNaturalist"  # no Enter key to name
    ctx.close()


def test_the_panel_keeps_focus_and_announces_each_card(browser, site):
    base, _ = site
    page = level_3(browser, base)
    stub_taxa(page)
    cards = page.locator("#grid .card")
    label = cards.nth(0).locator(".title i").first.inner_text()
    look = cards.nth(0).locator(".look i").inner_text()
    cards.nth(0).locator(".title").click()
    live = page.locator("#cplive")
    assert live.get_attribute("aria-live") == "polite"
    assert live.text_content().endswith(f", {label} to {look}") and live.text_content().startswith(
        "1 of "
    )
    inside = "document.getElementById('cpanel').contains(document.activeElement)"
    for key in ["Tab"] * 12 + ["Shift+Tab"] * 12:
        page.keyboard.press(key)
        assert page.evaluate(inside), key
    page.keyboard.press("Escape")
    page.keyboard.press("j")  # Esc closed it: j moves on the grid, the panel stays shut
    assert not page.locator("#cpanel").is_visible()
    cards.nth(0).locator(".title").click()
    page.locator("#cpj").click()
    assert live.text_content().startswith("2 of ")
    page.focus("#cps")
    page.keyboard.press("Enter")  # Skip from the keyboard: focus stays on it, the card is announced
    assert page.evaluate("document.activeElement.id") == "cps" and live.text_content().startswith(
        "Skipped. 3 of "
    )
    page.locator("#cpj").click()  # only Skip says so
    assert live.text_content().startswith("4 of ")
    assert page.errors == []


def test_the_panel_loads_the_next_cards_runner_up_ahead(browser, site):
    base, _ = site
    page = level_3(browser, base)
    stub_taxa(page)
    asked = []
    page.on("request", lambda r: asked.append(r.url) if "/v1/taxa?" in r.url else None)
    page.wait_for_selector("#grid .card .why i", state="attached")  # the runner-up file is in
    rivals = page.evaluate(
        "[...document.querySelectorAll('#grid .card')].slice(0, 4)"
        ".map(c => (c.querySelector('.why i') || {}).textContent)"
    )
    page.locator("#grid .card .title").first.click()
    want = {r for r in rivals if r}
    page.wait_for_function(
        f"() => {len(want)} <= performance.getEntriesByType('resource')"
        ".filter(e => e.name.includes('/v1/taxa?')).length",
        timeout=10000,
    )  # the gate asks one a second
    got = {parse_qs(urlparse(u).query)["q"][0] for u in asked}
    assert want <= got and len(want) > 1
    assert page.errors == []
