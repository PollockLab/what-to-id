"""The Food web grid's buttons are big enough to tap, and the study's fold says what it opens."""

import os

import pytest

from . import foodweb_page
from . import test_embeddings_browser as eb
from .foodweb_page import build_site, open_page

browser = eb.browser
HASH = "#q=eats&x=Strix varia"
SHOTS = os.environ.get("FW_SHOTS")  # a directory: also save screenshots there
BUTTONS = "#mx button"


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    yield from build_site(tmp_path_factory.mktemp("fw-touch-site"))


def _shot(page, name):
    if SHOTS:  # FW_TAG names the run, e.g. before or after
        page.screenshot(
            path=f"{SHOTS}/{os.environ.get('FW_TAG', 'after')}-{name}.png", full_page=True
        )


def _open(browser, url, width, coarse=False):
    ctx = browser.new_context(
        has_touch=coarse, is_mobile=coarse, viewport={"width": width, "height": 900}
    )
    page = ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.route("https://script.google.com/**", lambda r: r.abort())
    page.add_init_script(foodweb_page.ALL_SOURCES)
    page.goto(url)
    page.wait_for_function("window.__food && window.__text")
    page.click("#focusb")  # the grid folds behind one button while labelling
    return page


BIG = """() => { const t = document.querySelector('#mx table');
  for (const r of [...t.rows]) { const c = r.cells[r.cells.length - 1];
    for (let i = 0; i < 9; i++) r.append(c.cloneNode(true)); }
  for (let i = 0; i < 14; i++) t.append(t.rows[1].cloneNode(true)); }"""


def _undersized(page):
    return page.evaluate(
        """sel => [...document.querySelectorAll(sel)].map(b => b.getBoundingClientRect())
        .filter(r => r.width < 24 || r.height < 24).length""",
        BUTTONS,
    )


@pytest.mark.parametrize("width", [375, 1280])
@pytest.mark.parametrize("hash_", [HASH, ""])  # one predator's web, then the whole web
def test_grid_buttons_are_at_least_24px_and_the_page_does_not_scroll_sideways(
    browser, base, width, hash_
):
    page = _open(browser, base + hash_, width)
    if width < 700:
        page.click("#s2")  # the grid is folded on a phone
    _shot(page, f"{width}-{'one' if hash_ else 'whole'}")
    assert page.locator(BUTTONS).count() >= 3
    assert _undersized(page) == 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.errors == []


def test_a_big_grid_scrolls_inside_its_box_not_the_page(browser, base):
    page = _open(browser, base + HASH, 375)
    page.click("#s2")
    page.evaluate(BIG)
    assert page.locator("#mx td button").count() >= 100 and _undersized(page) == 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    _shot(page, "375-big")


def test_grid_buttons_are_larger_on_a_touch_screen(browser, base):
    page = _open(browser, base + HASH, 375, coarse=True)
    page.click("#s2")
    assert page.evaluate(
        "sel => [...document.querySelectorAll(sel)].every(b => b.offsetHeight >= 44)",
        BUTTONS,
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_the_studys_grid_fold_is_a_labelled_button_you_can_reach(browser, tmp_path, monkeypatch):
    monkeypatch.setattr(foodweb_page, "VLM", {"model": "t", "obs": {"1": {"p": 0.99, "prey": []}}})
    page = open_page(browser, next(build_site(tmp_path)) + HASH, study=True)
    page.set_viewport_size({"width": 375, "height": 800})
    page.click("#focusb")  # the grid folds behind one button while labelling
    fold = page.locator(".st2 .fold")
    summary = fold.locator("> summary")
    assert fold.get_attribute("open") is None  # photos first on a phone
    assert summary.get_attribute("aria-expanded") == "false"
    assert "grid" in summary.inner_text().lower()
    assert summary.bounding_box()["height"] >= 24
    _shot(page, "375-study-folded")
    summary.focus()
    page.keyboard.press("Enter")
    expect = pytest.importorskip("playwright.sync_api").expect
    expect(summary).to_have_attribute("aria-expanded", "true")  # the toggle event is async
    assert fold.get_attribute("open") == ""
    _shot(page, "375-study-open")
