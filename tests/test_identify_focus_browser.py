"""Focus and scroll come back where a visitor left them on the national Identify page: after a
province picked before the records are in, after a record closed, and after About on a phone.
iNaturalist is stubbed."""

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_province_browser as pb

browser = eb.browser
levelled = pb.levelled


def _cold(browser, base, address, width=1280):
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.goto(f"{base}/identify.html{address}")
    page.wait_for_selector("#grid .card .ph img")
    return page


@pytest.mark.parametrize("lang, keys", [("", False), ("?lang=fr", True)])
def test_a_province_picked_before_the_records_leaves_focus_on_where(browser, levelled, lang, keys):
    page = _cold(browser, levelled, lang + "#lvl=1&mix=7")
    page.click("#bwhere")
    with page.expect_event("load"):
        if keys:
            page.keyboard.type("Ont")
        else:
            page.select_option("#prov", label="Ontario")
    page.wait_for_selector("#grid .card .ph img")
    assert "prov=Ontario" in page.url
    assert page.evaluate("document.activeElement.id") == "bwhere" and page.errors == []


@pytest.mark.parametrize("how", ["back", "x", "Escape"])
def test_a_closed_record_leaves_the_list_where_it_was(browser, levelled, how):
    page = _cold(browser, levelled, "#prov=Ontario&lvl=1&mix=7")
    page.evaluate("scrollTo(0, 600)")
    card = page.evaluate(
        "[...document.querySelectorAll('#grid .card')].find(c => { const r ="
        " c.getBoundingClientRect(); return r.top > 150 && r.bottom < 700 }).dataset.id"
    )
    page.click(f"#grid .card[data-id='{card}'] .ph")
    page.wait_for_selector("#cpx")
    assert page.evaluate("scrollY") != 600  # the narrower list moved the card
    if how == "back":
        page.go_back()
    elif how == "x":
        page.click("#cpx")
    else:
        page.keyboard.press("Escape")
    page.wait_for_function("!document.body.classList.contains('cpon')")
    page.wait_for_timeout(300)
    assert page.evaluate("scrollY") == 600
    assert page.evaluate("document.activeElement.dataset.id") == card and page.errors == []


def test_a_record_opened_again_by_forward_closes_with_its_card_in_view(browser, levelled):
    page = _cold(browser, levelled, "#prov=Ontario&lvl=1&mix=7")
    page.evaluate("scrollTo(0, 600)")
    page.click("#grid .card:nth-child(11) .ph")
    page.wait_for_selector("#cpx")
    page.go_back()
    page.wait_for_function("!document.body.classList.contains('cpon')")
    page.evaluate("scrollTo(0, document.body.scrollHeight)")
    page.go_forward()
    page.wait_for_selector("#cpx")
    page.keyboard.press("Escape")
    page.wait_for_function("!document.body.classList.contains('cpon')")
    page.wait_for_timeout(300)
    top, bottom = page.evaluate(
        "(r => [r.top, r.bottom])(document.activeElement.getBoundingClientRect())"
    )
    assert page.evaluate("document.activeElement.matches('#grid .card')")
    assert top >= 0 and bottom <= 800 and page.errors == []


def test_about_closes_on_escape_on_a_phone(browser, levelled):
    ctx = browser.new_context(viewport={"width": 390, "height": 800}, has_touch=True)
    page = ctx.new_page()
    eb.stub_inat(page, None)
    page.route(ib.WTB, lambda r: r.abort())
    page.goto(f"{levelled}/identify.html#lvl=1&mix=7")
    page.wait_for_selector("#grid .card .ph img")
    page.locator("#helpb").tap()  # a first tap also shows the control's tip, over the sheet
    page.wait_for_function("help.open")
    page.keyboard.press("Escape")
    page.wait_for_function("!help.open")
    assert page.evaluate("document.activeElement.id") == "helpb"
    ctx.close()
