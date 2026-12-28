"""Identify's photo-first cards in Chromium: the photo carousel (arrows, keys, dots), the
proposed species line, and the detail lent to the compare panel. iNaturalist is stubbed."""

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_flow_browser as fb

browser = eb.browser
site = ib.site


def test_the_carousel_flips_with_arrows_and_keys(browser, site):
    base, _ = site
    page = ib.open_identify(browser, base, "#lvl=3")
    page.wait_for_selector("#grid .card .car .flip.nxt:visible")
    card = page.locator("#grid .card").first
    car = card.locator(".car")
    n = car.locator(".dots span").count()
    assert n >= 2 and car.get_attribute("data-at") == "0"
    assert card.locator(".flip.nxt").get_attribute("aria-label") == "Next photo"
    card.locator(".flip.nxt").click()
    assert car.get_attribute("data-at") == "1" and card.locator(".cap").inner_text()
    assert not page.locator("#cpanel").is_visible()  # an arrow flips, it does not open the panel
    card.focus()
    page.keyboard.press("ArrowLeft")
    assert car.get_attribute("data-at") == "0"
    page.keyboard.press("ArrowLeft")
    assert car.get_attribute("data-at") == str(n - 1)
    assert page.errors == []


def test_the_face_names_the_proposal_and_the_panel_borrows_the_detail(browser, site):
    base, _ = site
    page = ib.open_identify(browser, base, "#lvl=3")
    page.wait_for_selector("#grid .card .look", state="attached")
    card = page.locator("#grid .card").first
    look = card.locator(".look i").inner_text()
    assert card.locator(".face .hl").inner_text() == f"{look}?"
    assert card.locator(".face .from").inner_text().startswith("from ")
    card.locator(".car").click()
    page.wait_for_selector("#cpanel #cpdet .det", state="attached")
    assert card.locator(".det").count() == 0
    page.keyboard.press("Escape")
    page.wait_for_function("document.querySelector('#grid .card .det')")
    assert page.errors == []


def test_a_look_alike_file_that_lands_late_does_not_turn_the_label_into_a_pick(browser, site):
    page = browser.new_page()
    eb.stub_inat(page, None)
    fb.stub_taxa(page)
    looks, asked = [], []
    page.route("**/pool-levels-looks.*", lambda r: looks.append(r))
    page.route(
        "https://api.inaturalist.org/v1/identifications/similar_species*",
        lambda r: asked.append(r),
    )
    page.goto(f"{site[0]}/identify.html#lvl=5")
    page.wait_for_function(f"({eb.POOL}) && __identify.level() === 5")
    page.locator('#grid .card[data-lv="5"], #grid .card[data-lv="2"]').first.locator(
        ".title"
    ).click()
    page.wait_for_selector("#cpanel:visible")
    for _ in range(200):
        if looks and asked:
            break
        page.wait_for_timeout(50)
    assert looks and asked
    for r in looks:
        r.continue_()
    page.wait_for_function("__identify.looked()")
    while asked:
        asked.pop().fallback()
        page.wait_for_timeout(100)
    row = page.locator("#cprefs .cpref").first
    row.wait_for()
    assert row.locator("h3").inner_text().startswith("Label Taxon")
    assert row.locator(".cpsrc").count() == 0


def test_a_suggestion_whose_name_search_is_refused_says_so_and_can_be_retried(browser, site):
    base, _ = site
    page = fb.level_3(browser, base)
    fb.stub_taxa(page)

    def refuse(route):
        route.fulfill(status=403, headers={"access-control-allow-origin": "*"}, body="")

    page.route("https://api.inaturalist.org/v1/taxa?*", refuse)
    page.locator("#grid .card .title").first.click()
    page.wait_for_selector("#cprefs .cpref")
    assert "did not answer" in page.inner_text("#cprefs")
    page.unroute("https://api.inaturalist.org/v1/taxa?*", refuse)
    page.locator("#cprefs button.lnk").first.click()
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length === 6")
    assert "did not answer" not in page.inner_text("#cprefs")
    assert page.errors == []


def test_a_refused_runner_up_search_says_so_and_a_card_left_early_asks_no_more(browser, site):
    base, _ = site
    page = fb.level_3(browser, base)
    fb.stub_taxa(page)
    names, similar, held = [], [], []
    page.on("request", lambda r: similar.append(r.url) if "similar_species" in r.url else None)

    def second_refused(route):
        names.append(route.request.url)
        if names[0] == route.request.url:
            return route.fallback()
        route.fulfill(status=403, headers={"access-control-allow-origin": "*"}, body="")

    page.route("https://api.inaturalist.org/v1/taxa?*", second_refused)
    page.locator("#grid .card .title").first.click()
    page.wait_for_selector("#cprefs .cpref")
    assert page.locator("#cprefs .cpref").count() == 6  # the suggestion itself loaded
    assert "did not answer" in page.inner_text("#cprefs")
    assert page.errors == []

    page = fb.level_3(browser, base)
    fb.stub_taxa(page)
    left = []
    page.on("request", lambda r: similar.append(r.url) if "similar_species" in r.url else None)

    def hold(route):
        route.fallback() if left else held.append(route)

    page.route("https://api.inaturalist.org/v1/taxa?*", hold)
    page.locator("#grid .card .title").first.click()
    for _ in range(100):
        if any(r.request.url == names[0] for r in held):
            break
        page.wait_for_timeout(50)
    assert names[0] in [r.request.url for r in held]  # the suggestion's own search is out
    similar.clear()
    page.keyboard.press("Escape")
    page.wait_for_selector("#cprefs", state="hidden")
    left.append(True)
    for route in held:
        route.fallback()
    page.wait_for_timeout(4000)  # past the queue's one a second
    assert similar == []
    assert page.errors == []
