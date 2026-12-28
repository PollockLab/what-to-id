"""The compare panel in Chromium: the record's photos large and zoomable, each candidate with
a row of reference photos and a range map with the record's point, and the keys that step through
them. iNaturalist is stubbed."""

from urllib.parse import parse_qs, urlparse

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_ranges_browser as rb

browser = ib.browser
site = rb.site  # two range cells, records 0-9
SIMILAR = (901, 902, 903)
CORS = {"access-control-allow-origin": "*"}


def open_compare(browser, base, size=(1280, 900)):
    """Level 1 with iNaturalist stubbed: each similar species has 5 reference photos, each
    observation 3 photos; `page.taxa` holds the taxa requests."""
    page = browser.new_page(viewport={"width": size[0], "height": size[1]})
    page.errors, page.taxa = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.route(ib.WTB, lambda r: r.abort())

    def api(route):
        url = route.request.url
        path = url.split("/v1/", 1)[1]
        if path.startswith("identifications/similar_species"):
            body = {
                "results": [{"count": 5, "taxon": {"id": t, "name": f"Sim {t}"}} for t in SIMILAR]
            }
        elif path.startswith("taxa/"):
            page.taxa.append(parse_qs(urlparse(url).query))
            ids = [int(i) for i in path.split("?")[0].split("/")[1].split(",")]
            photos = [
                {"photo": {"url": f"https://static.inaturalist.org/photos/{k}/square.jpg"}}
                for k in range(5)
            ]
            body = {  # only the similar species come back whole; the others keep the table's row
                "results": [
                    {
                        "id": i,
                        "name": f"Sim {i}",
                        "taxon_photos": photos,
                        "wikipedia_summary": "Feathery " * 20,
                    }
                    for i in ids
                    if i in SIMILAR
                ]
            }
        else:
            body = {"results": []}
        route.fulfill(json=body, headers=CORS)

    page.route("https://api.inaturalist.org/v1/**", api)
    eb.stub_inat(page, None)

    def observations(route):
        ids = [int(i) for i in parse_qs(urlparse(route.request.url).query)["id"][0].split(",")]
        photos = [
            {"url": f"https://static.inaturalist.org/photos/{k}/square.jpg"} for k in range(3)
        ]
        results = [
            {
                "id": i,
                "quality_grade": "needs_id",
                "observed_on": "2026-05-01",
                "place_guess": "Vancouver, BC",
                "photos": photos,
                "taxon": {"name": f"Taxon {i}"},
            }
            for i in ids
        ]
        route.fulfill(json={"results": results}, headers=CORS)

    page.route("https://api.inaturalist.org/v1/observations*", observations)  # the later route wins
    page.goto(f"{base}/identify.html#lvl=1")
    page.wait_for_function(eb.POOL + " && __identify.ranges()")
    page.wait_for_selector("#grid .card .links", state="attached")
    page.locator('#grid .card[data-id="1000"] .car').click()  # record 0: its label has a range
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length === 4")
    return page


def test_each_candidate_has_a_photo_row_and_a_range_map(browser, site):
    page = open_compare(browser, site)
    rows = page.locator("#cprefs .cpref")
    names = rows.locator("h3 .cn, h3 i").all_inner_texts()
    assert names[0].startswith("Taxon") and names[1:] == [
        "Sim 901",
        "Sim 902",
        "Sim 903",
    ]  # the data's order
    assert rows.nth(1).locator(".cpph img").count() == 5
    assert "5 photos" in rows.nth(1).locator(".cptools").inner_text()
    assert rows.nth(1).locator(".cpph").get_attribute("aria-label") == "Reference photos of Sim 901"
    assert (
        "No reference photo" in rows.nth(0).inner_text()
    )  # the table row, no photos fetched for it
    first = rows.nth(0).locator(".cpmap")
    assert (
        first.locator("canvas").is_visible()
        and first.locator("canvas").get_attribute("role") == "img"
    )
    assert first.locator(".cpmapcap").inner_text() in ("Record in range", "Record outside range")
    assert first.locator("canvas").get_attribute("aria-label").startswith("Range of Taxon")
    assert rows.nth(1).locator(".cpmapcap").inner_text() == "No range map"  # not in the range file
    assert rows.nth(1).locator("canvas").is_hidden()
    assert all(q["preferred_place_id"] == ["7085"] for q in page.taxa)
    assert page.errors == []


def test_the_keys_step_candidates_reference_photos_and_the_records_photos(browser, site):
    page = open_compare(browser, site)
    rows = page.locator("#cprefs .cpref")
    assert rows.nth(0).get_attribute("aria-current") == "true"
    page.keyboard.press("ArrowDown")
    assert (
        rows.nth(1).get_attribute("aria-current") == "true"
        and rows.nth(0).get_attribute("aria-current") is None
    )
    page.keyboard.press("ArrowRight")
    page.wait_for_function(
        "document.querySelector('#cprefs .cpref:nth-child(2) .cpph').scrollLeft > 0"
    )
    page.keyboard.press("ArrowLeft")
    page.wait_for_function(
        "document.querySelector('#cprefs .cpref:nth-child(2) .cpph').scrollLeft === 0"
    )
    page.keyboard.press("ArrowUp")
    page.keyboard.press("ArrowUp")  # stops at the first
    assert rows.nth(0).get_attribute("aria-current") == "true"
    big = page.locator("#cpobs .cpbig")
    assert (
        big.get_attribute("alt") == "Observation photo 1 of 3"
        and page.locator("#cpobs .cpthumb").count() == 3
    )
    page.keyboard.press("Shift+ArrowRight")
    assert big.get_attribute("alt") == "Observation photo 2 of 3"
    assert page.locator("#cpobs .cpthumb").nth(1).get_attribute("aria-pressed") == "true"
    page.keyboard.press("Shift+ArrowLeft")
    page.keyboard.press("Shift+ArrowLeft")  # wraps to the last
    assert big.get_attribute("alt") == "Observation photo 3 of 3"
    stage = page.locator("#cpobs .cpstage")
    assert stage.get_attribute("aria-pressed") == "false"
    page.keyboard.press("z")
    assert stage.get_attribute("aria-pressed") == "true" and "zoom" in stage.get_attribute("class")
    stage.click()  # a click zooms back out
    assert stage.get_attribute("aria-pressed") == "false"
    page.keyboard.press("Escape")
    assert not page.locator("#cpanel").is_visible()
    assert page.errors == []


def test_the_panel_holds_the_record_beside_the_candidates_on_a_wide_screen(browser, site):
    page = open_compare(browser, site, (1440, 900))
    left, right = page.locator(".cpl").bounding_box(), page.locator(".cpr").bounding_box()
    assert left["x"] + left["width"] <= right["x"] and abs(left["y"] - right["y"]) < 2
    panel = page.locator("#cpanel").bounding_box()
    assert panel["x"] + panel["width"] == 1440 and panel["height"] == 900
    assert (
        page.evaluate("document.querySelector('main').getBoundingClientRect().right")
        <= panel["x"] + 1
    )
    page.set_viewport_size({"width": 390, "height": 844})  # one column on a phone
    left, right = page.locator(".cpl").bounding_box(), page.locator(".cpr").bounding_box()
    assert right["y"] >= left["y"] + left["height"] - 1
    assert page.evaluate("document.querySelector('#cpanel').scrollWidth <= 390")
    assert page.errors == []


def test_the_shortcuts_are_folded_and_identify_is_as_tall_as_its_neighbours(browser, site):
    page = open_compare(browser, site)
    keys = page.locator("#cpkeys")
    assert keys.locator("summary").inner_text() == "Keyboard shortcuts"
    assert keys.locator("p").is_hidden()
    keys.locator("summary").click()
    text = keys.locator("p").inner_text()
    assert text.startswith("Up and down: species.")
    for key in ("s: skip", "u: undo", "c: copy the name"):
        assert key in text
    summary = page.locator("#cprefs .cpref").nth(1).locator(".cpsum").inner_text()
    assert summary.endswith("Feathery…")  # cut between words
    for width in (1280, 390):
        page.set_viewport_size({"width": width, "height": 844})
        tall = [page.locator(b).bounding_box()["height"] for b in ("#cps", "#cpo")]
        assert tall[1] >= tall[0], width
    assert page.errors == []


def test_a_refused_lookup_says_so_and_retry_fills_it_in(browser, site):
    """iNaturalist refusing requests is not a species with no photo and no look-alike."""
    page = open_compare(browser, site)
    page.keyboard.press("Escape")
    page.add_init_script("var st=setTimeout;setTimeout=(f,t,...a)=>st(f,t>=1000?10:t,...a)")
    refuse = {"on": True}

    def busy(route):
        if refuse["on"]:
            route.fulfill(status=429, body="{}", headers=CORS)
        else:
            route.fallback()

    page.route("https://api.inaturalist.org/v1/**", busy)
    page.reload()
    page.wait_for_function(eb.POOL + " && __identify.ranges()")
    page.locator('#grid .card[data-id="1000"] .title').click()
    page.wait_for_selector("#cprefs .cpref")
    page.wait_for_selector("#cpobs .lnk")
    panel = page.locator("#cpanel").inner_text()
    assert "iNaturalist did not answer" in page.locator("#cprefs").inner_text()
    for untrue in ("No reference photo", "no mix-ups", "No photo on iNaturalist"):
        assert untrue not in panel, untrue
    refuse["on"] = False
    page.locator("#cprefs .lnk").click()
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length === 4")
    page.wait_for_selector("#cpobs img")
    assert "did not answer" not in page.locator("#cpanel").inner_text()
    assert page.errors == []


def test_a_label_above_genus_is_never_called_easy_to_tell(browser, site):
    page = open_compare(browser, site)
    page.route(  # iNaturalist refuses look-alikes above genus; the observation gives no rank here
        "https://api.inaturalist.org/v1/identifications/similar_species*",
        lambda r: r.fulfill(status=422, body="{}", headers=CORS),
    )

    def family(route):
        ids = route.request.url.split("/taxa/", 1)[1].split("?")[0].split(",")
        body = {"results": [{"id": int(i), "name": f"Fam {i}", "rank_level": 30} for i in ids]}
        route.fulfill(json=body, headers=CORS)

    page.route("https://api.inaturalist.org/v1/taxa/**", family)
    page.reload()
    page.wait_for_function(eb.POOL)
    page.locator("#grid .card .title").first.click()
    page.wait_for_selector("#cprefs > p:not(.cpwait)")
    said = page.locator("#cprefs > p").inner_text()
    assert said == "Look-alikes are listed only for a genus or a species."
    assert page.errors == []


def test_a_phone_panel_stays_at_the_photo_until_a_candidate_is_picked(browser, site):
    page = open_compare(browser, site, size=(320, 420))  # the first candidate is below the fold
    top = "document.querySelector('#cpanel').scrollTop"
    assert page.evaluate(top) == 0 and page.locator("#cpanel").get_attribute("role") == "dialog"
    page.keyboard.press("ArrowDown")
    page.wait_for_function(f"{top} > 0")
    assert page.errors == []


def test_the_record_stays_in_view_beside_the_look_alikes_on_a_phone(browser, site):
    page = open_compare(browser, site, size=(390, 640))
    mini, foot = page.locator("#cpmini button"), page.locator(".cpref").last
    assert not mini.is_visible()
    before = foot.evaluate("e => e.offsetTop")
    for _ in range(3):
        page.keyboard.press("ArrowDown")
    mini.wait_for()
    assert foot.evaluate("e => e.offsetTop") == before
    name = page.inner_text("#cphead")
    assert mini.inner_text().split("\n") == [name, "Back to the photo"]
    src = "s => document.querySelector(s).src"
    assert page.evaluate(src, "#cpmini img") == page.evaluate(src, ".cpbig")
    page.keyboard.press("Shift+ArrowRight")
    assert page.evaluate(src, "#cpmini img") == page.evaluate(src, ".cpbig")
    for _ in range(2):  # back up the list: no candidate hides behind it
        page.keyboard.press("ArrowUp")
        page.wait_for_timeout(100)
        if mini.is_visible():
            assert page.locator(".cpref.on").bounding_box()["y"] >= (
                mini.bounding_box()["y"] + mini.bounding_box()["height"]
            )
    page.locator(".cpref").last.scroll_into_view_if_needed()
    mini.wait_for()
    at = page.evaluate("document.querySelector('#cpanel').scrollTop")
    page.evaluate("document.querySelector('.cpstage').focus({preventScroll: true})")
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("document.activeElement.closest('#cpmini') !== null")
    assert page.evaluate("document.querySelector('#cpanel').scrollTop") == at
    page.keyboard.press("Enter")
    mini.wait_for(state="hidden")
    assert page.evaluate("document.querySelector('#cpanel').scrollTop") == 0
    assert page.evaluate("document.activeElement.className") == "cpstage"
    assert page.errors == []


def test_the_phone_photo_bar_never_keeps_an_earlier_photo_or_covers_the_name_list(browser, site):
    page = open_compare(browser, site, size=(390, 640))
    mini = page.locator("#cpmini button")
    down = "document.querySelector('#cpanel').scrollTop = 500"
    src = "s => document.querySelector(s).src"
    page.evaluate(down)
    mini.wait_for()
    page.evaluate("document.querySelectorAll('.cpstrip button')[1].click()")  # a thumbnail
    assert page.evaluate(src, "#cpmini img") == page.evaluate(src, ".cpbig")
    page.keyboard.press("Escape")
    page.locator("#grid .card").nth(1).locator(".title").click()
    assert not mini.is_visible()
    page.wait_for_selector(".cpref")  # long enough to scroll
    page.wait_for_selector(".cpstage")
    page.evaluate(down)
    mini.wait_for(timeout=5000)
    assert mini.inner_text().split("\n")[0] == page.inner_text("#cphead")
    z = "s => +getComputedStyle(document.querySelector(s)).zIndex"
    assert page.evaluate(z, ".cpbar") > page.evaluate(z, "#cpmini")
    foot = "document.querySelector('.cpbar').offsetHeight"
    pad = "parseFloat(getComputedStyle(document.querySelector('#cpanel')).scrollPaddingBottom)"
    assert page.evaluate(f"{pad} > {foot}")  # Tab stops clear of the foot, however tall
    mini.focus()
    page.set_viewport_size({"width": 640, "height": 400})  # on its side: no room for it
    page.wait_for_function("document.activeElement.closest('#cpanel')")  # focus stays in the panel
    page.evaluate(down)
    page.wait_for_timeout(100)
    assert not mini.is_visible()
    assert page.errors == []


def test_a_phone_message_floats_above_the_bar_and_moves_no_button(browser, site):
    page = open_compare(browser, site, size=(390, 640))
    box = "s => JSON.stringify(document.querySelector(s).getBoundingClientRect())"
    bar, go = page.evaluate(box, ".cpbar"), page.evaluate(box, "#cpo")
    assert page.evaluate("document.querySelector('#cpt').offsetHeight") == 0  # no blank line
    page.evaluate("document.querySelector('#cpt').textContent = 'Copied, paste in iNat'")
    assert page.evaluate(box, ".cpbar") == bar and page.evaluate(box, "#cpo") == go
    note, top = page.locator("#cpt").bounding_box(), page.locator(".cpbar").bounding_box()["y"]
    assert note["height"] > 10 and note["y"] + note["height"] <= top + 1


def test_the_panel_shows_the_cards_photo_until_inaturalist_answers(browser, site):
    page = open_compare(browser, site)
    page.keyboard.press("Escape")
    page.add_init_script("var st=setTimeout;setTimeout=(f,t,...a)=>st(f,t>=1000?10:t,...a)")
    refuse = {"on": True}
    page.route(
        "https://api.inaturalist.org/v1/observations*",
        lambda r: r.fulfill(status=429, body="{}", headers=CORS) if refuse["on"] else r.fallback(),
    )
    page.reload()
    page.wait_for_function(eb.POOL + " && __identify.ranges()")
    # a card with a photo is never `bad`, so the retry of the refused cards passes it over
    page.evaluate("""async () => { const c = document.createElement('canvas'), i = new Image();
        i.src = c.toDataURL(); await i.decode();
        const li = document.querySelector('#grid .card[data-id="1000"]');
        const ph = li.querySelector('.ph');
        ph.classList.remove('bad'); ph.replaceChildren(i); li.querySelector('.title').click(); }""")
    page.wait_for_selector("#cpobs .lnk")
    assert page.locator("#cpobs img").get_attribute("src").startswith("data:image/png")
    assert page.locator("#cpobs img").count() == 1
    refuse["on"] = False
    page.focus("#cpobs .cpstage")
    page.locator("#cpobs .lnk").evaluate("b => b.onclick()")
    page.wait_for_function("document.querySelectorAll('#cpobs .cpthumb').length === 3")
    assert page.evaluate("document.activeElement.className") == "cpstage"
    page.keyboard.press("k")  # another card: Enter opens iNaturalist again, not the photo
    assert page.evaluate("document.activeElement.id") == "cpanel"
    assert page.errors == []


# Safari names a timeout AbortError
@pytest.mark.parametrize("name", ["TimeoutError", "AbortError"])
def test_the_panel_says_when_inaturalist_is_busy_or_never_answers(browser, site, name):
    page = open_compare(browser, site)
    page.keyboard.press("Escape")
    page.add_init_script(
        """var st=setTimeout;setTimeout=(f,t,...a)=>st(f,t===5000?1500:t>=1000?10:t,...a);
        AbortSignal.timeout=()=>{const c=new AbortController();
          st(()=>c.abort(new DOMException('late','NAME')),300);return c.signal;}""".replace(
            "NAME", name
        )
    )
    busy = {"on": True}
    page.route(
        "https://api.inaturalist.org/v1/identifications/**",
        lambda r: r.fulfill(status=429, body="{}", headers=CORS) if busy["on"] else None,
    )
    page.reload()
    page.wait_for_function(eb.POOL + " && __identify.ranges()")
    page.locator('#grid .card[data-id="1000"] .title').click()
    page.wait_for_function("document.querySelector('.cpwait')?.textContent.includes('busy')")
    busy["on"] = False  # from here a request is left without an answer
    page.wait_for_selector("#cprefs .cpref")
    assert "iNaturalist did not answer" in page.locator("#cprefs").inner_text()
    assert page.errors == []


def test_tab_passes_the_closed_folds_and_reaches_every_control(browser, site):
    page = open_compare(browser, site)
    page.wait_for_selector("#cprefs a[href]")
    page.focus("#cpexp summary")
    seen = []
    for _ in range(60):
        page.keyboard.press("Tab")
        seen.append(page.evaluate("document.activeElement.id"))
    assert {"cpo", "cps", "cpx"} <= set(seen)
    page.focus("#cpexp summary")
    page.keyboard.press("Shift+Tab")
    assert page.evaluate("!document.activeElement.closest('#cpexp')") and page.errors == []


def test_compare_range_map_enlarges_on_click_hover_and_zooms(browser, site):
    """Clicking or hovering a candidate's mini range map opens #rpop with zoom and Escape focus."""
    page = open_compare(browser, site)
    rows = page.locator("#cprefs .cpref")
    btn0 = rows.nth(0).locator(".cpmap-btn")
    btn1 = rows.nth(1).locator(".cpmap-btn")
    assert not btn0.is_disabled() and btn0.get_attribute("aria-expanded") == "false"
    assert btn1.is_disabled()  # Sim 901 has no range map

    # Hover opens enlarged popover; moving away closes it
    pop = page.locator("#rpop")
    btn0.hover()
    pop.wait_for(state="visible", timeout=5000)
    assert pop.locator("canvas").bounding_box()["width"] >= 300
    assert "grid cell" in pop.locator(".rcap").inner_text()
    page.mouse.move(0, 0)
    pop.wait_for(state="hidden", timeout=5000)

    # Click pins it; zoom toggle and canvas click toggle Zoom near record <-> Full map
    btn0.click()
    pop.wait_for(state="visible", timeout=5000)
    assert btn0.get_attribute("aria-expanded") == "true"
    zbtn = pop.locator(".rzbtn")
    assert zbtn.inner_text() == "Zoom near record" and zbtn.get_attribute("aria-pressed") == "false"
    zbtn.click()
    assert zbtn.inner_text() == "Full map" and zbtn.get_attribute("aria-pressed") == "true"
    assert "zoomed" in (pop.locator("canvas").get_attribute("class") or "")
    pop.locator("canvas").click()
    assert zbtn.inner_text() == "Zoom near record" and zbtn.get_attribute("aria-pressed") == "false"

    # Escape closes #rpop first without closing #cpanel, returning focus to the map button
    page.keyboard.press("Escape")
    pop.wait_for(state="hidden", timeout=5000)
    assert page.locator("#cpanel").is_visible()
    assert page.evaluate("document.activeElement.className") == "cpmap-btn"

    # Stepping to the next card closes an open range popover
    btn0.click()
    pop.wait_for(state="visible", timeout=5000)
    page.locator("#cpj").click()
    pop.wait_for(state="hidden", timeout=5000)
    assert page.errors == []


def test_compare_range_map_can_overlay_primary_species_on_secondary_candidate(browser, site):
    """Inspecting a secondary candidate with a known range offers an overlay of the primary."""
    page = open_compare(browser, site)
    # Stub similar_species to return Bombus a (id 777) which has a range cell in rb.site
    page.route(
        "https://api.inaturalist.org/v1/identifications/similar_species*",
        lambda r: r.fulfill(
            json={"results": [{"count": 4, "taxon": {"id": 777, "name": "Bombus a"}}]},
            headers=CORS,
        ),
    )
    page.route(
        "https://api.inaturalist.org/v1/taxa/**",
        lambda r: r.fulfill(
            json={"results": [{"id": 777, "name": "Bombus a", "taxon_photos": []}]},
            headers=CORS,
        ),
    )
    page.reload()
    page.wait_for_function(eb.POOL + " && __identify.ranges()")
    page.wait_for_selector("#grid .card .links", state="attached")
    page.locator('#grid .card[data-id="1000"] .car').click()
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length === 2")
    sec_btn = page.locator("#cprefs .cpref").nth(1).locator(".cpmap-btn")
    assert not sec_btn.is_disabled()
    sec_btn.click()
    pop = page.locator("#rpop")
    pop.wait_for(state="visible", timeout=5000)
    cmp_btn = pop.locator(".rcmp")
    assert cmp_btn.is_visible() and cmp_btn.inner_text().startswith("Overlay Taxon")
    assert pop.locator(".rleg li").count() == 2
    cmp_btn.click()
    assert cmp_btn.get_attribute("aria-pressed") == "true"
    assert pop.locator(".rleg li").count() == 4  # secondary, primary, both, this record
    assert "both" in pop.locator(".rleg").inner_text()
    assert page.errors == []
