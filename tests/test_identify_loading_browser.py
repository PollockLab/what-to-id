"""The Identify page's loading states: a filter pressed before the records are in, a failed
download, and dimmed cards while a province's file is read."""

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_national_first_browser as nf
from . import test_identify_province_browser as pb

browser = eb.browser
national = nf.national
provinces = pb.national

H = "e => [e.getBoundingClientRect().top, e.parentElement.getBoundingClientRect().height]"
OPACITY = "e => +getComputedStyle(e).opacity"


def held_page(browser, base, width):
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{base}/identify.html")
    page.wait_for_selector("#grid .card .ph img")
    assert page.evaluate("window.__identify") is None and not held
    return page, held


@pytest.mark.parametrize("width", [390, 900])
@pytest.mark.parametrize("sel", ["#bwhat", "#bwhen", "#bwhere", "#bwho", "#sortb"])
def test_a_filter_pressed_first_loads_the_records_and_then_opens(browser, national, sel, width):
    base, _ = national
    page, held = held_page(browser, base, width)
    if not page.locator(sel).is_visible():
        pytest.skip("not drawn on this page")
    page.click(sel)
    page.wait_for_selector(sel + "[aria-busy=true]")
    # beside the count, on phones on the control alone: the count's row must not wrap
    page.wait_for_function(
        "wide => (n => n && /^Loading all/.test(n.textContent) && n.offsetWidth > 0 === wide)"
        "(document.querySelector('#count .ld'))",
        arg=width == 900,
    )
    assert page.get_attribute(sel, "aria-expanded") != "true"
    top = page.eval_on_selector("#count", H)
    eb.land(page, held)
    # the press did its work: the panel, or a phone's sheet
    page.wait_for_selector(".shx:visible" if width == 390 else sel + "[aria-expanded=true]")
    assert page.get_attribute(sel, "aria-busy") is None
    assert page.locator("#count .ld").count() == 0
    if width == 900:  # a phone's sheet covers it
        assert page.eval_on_selector("#count", H) == top  # its row did not move or grow
    if sel != "#bwhere":  # its map needs MapLibre, stubbed out here
        assert page.errors == []


def test_a_phone_sheet_shut_while_the_records_load_stays_shut(browser, national):
    page, held = held_page(browser, national[0], 390)
    page.click(".cat.more")
    page.click("#bsheet .shx")
    page.wait_for_selector(".cat.more:not([aria-busy])")
    eb.land(page, held)
    page.wait_for_function("document.body.dataset.pool")
    page.wait_for_timeout(200)
    assert page.locator("#bsheet").is_hidden() and page.errors == []
    page.click(".cat.more")
    page.wait_for_selector("#bsheet[open] #groups .gb", state="attached")


def test_a_failed_download_keeps_the_cards_and_the_next_press_tries_again(browser, national):
    base, pts = national
    page, held = held_page(browser, base, 900)
    n = page.locator("#grid .card").count()
    page.unroute(eb.POOL_FILE)
    page.route(eb.POOL_FILE, lambda r: r.abort())
    page.click("#bwhat")
    page.wait_for_function("/Could not load/.test(document.querySelector('#status').textContent)")
    assert page.locator("#grid .card").count() == n
    assert page.get_attribute("#bwhat", "aria-busy") is None
    page.unroute(eb.POOL_FILE)
    page.click("#bwhat")
    page.wait_for_selector("#bwhat[aria-expanded=true]")
    assert page.evaluate("__identify.total()[6]") == len(pts)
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


def test_the_chosen_tab_is_marked_while_its_records_load(browser, national):
    base, _ = national
    page = browser.new_page()
    eb.stub_inat(page, None)
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    # a filter with no first list built, so nothing is drawn before the records
    page.goto(f"{base}/identify.html#months=6&lvl=all")
    page.wait_for_function("/^Loading/.test(document.querySelector('#status').textContent)")
    page.wait_for_selector("#tabs [data-lv='6'][aria-selected=true][tabindex='0']")
    assert page.locator("#tabs [aria-selected=true]").count() == 1
    assert page.locator("#grid .card").count() == 0
