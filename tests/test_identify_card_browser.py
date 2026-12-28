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
