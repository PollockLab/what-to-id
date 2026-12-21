"""The Identify page's loading states: dimmed filters and a note while the pool loads, dimmed cards
while a province's file is read."""

import re

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_national_first_browser as nf
from . import test_identify_province_browser as pb

browser = eb.browser
national = nf.national
provinces = pb.national

POOL = re.compile(r"/pool-\d+\.\w+\.bin")
H = "e => [e.getBoundingClientRect().top, e.parentElement.getBoundingClientRect().height]"
OPACITY = "e => +getComputedStyle(e).opacity"


def held_page(browser, base, width):
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(POOL, lambda r: held.append(r))
    with page.expect_request(POOL):
        page.goto(f"{base}/identify.html")
    page.wait_for_selector("#grid .card")
    assert page.evaluate("window.__identify") is None and held
    return page, held


def release(page, held):
    for r in held:
        r.continue_()
    page.wait_for_function("window.__identify")
    page.wait_for_function("!document.getElementById('bwhat').disabled")


def test_filters_dim_and_the_note_shows_until_the_pool_lands(browser, national):
    base, _ = national
    page, held = held_page(browser, base, 900)
    for sel in ("#bwhat", "#bwhere", "#cats button.cat"):
        assert page.locator(sel).first.is_disabled()
        assert page.eval_on_selector(sel, OPACITY) < 1, sel
    note = page.locator("#count .ld")
    assert "loading all" in note.inner_text() and note.bounding_box()["width"] > 0
    top = page.eval_on_selector("#count", H)
    release(page, held)
    for sel in ("#bwhat", "#bwhere", "#cats button.cat"):
        assert page.eval_on_selector(sel, OPACITY) == 1, sel
    assert page.locator("#count .ld").count() == 0
    assert page.eval_on_selector("#count", H) == top  # its row did not move or grow
    assert page.errors == []


def test_cards_dim_while_the_province_file_is_read(browser, provinces):
    page = ib.open_identify(browser, provinces, "#lvl=all", size=(900, 900))
    page.wait_for_function("__identify.total()[6] > 0")
    held = []
    page.route("**/pool-admin1*", lambda r: held.append(r))
    pb._where(page)
    page.select_option("#prov", label="Quebec")
    page.wait_for_function("document.getElementById('grid').getAttribute('aria-busy') === 'true'")
    page.wait_for_function("document.querySelectorAll('#grid .card').length > 0")
    for _ in range(50):
        if held:
            break
        page.wait_for_timeout(100)
    assert held
    assert all(o < 1 for o in page.eval_on_selector_all("#grid .card", f"l => l.map({OPACITY})"))
    assert "Reading the provinces" in page.inner_text("#count")
    held[0].continue_()
    page.wait_for_function("!document.getElementById('grid').hasAttribute('aria-busy')")
    assert all(o == 1 for o in page.eval_on_selector_all("#grid .card", f"l => l.map({OPACITY})"))
    assert page.errors == []
