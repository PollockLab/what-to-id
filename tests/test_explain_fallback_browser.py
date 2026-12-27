"""site_assets/explain.js without the Popover API (Safari <17, Firefox <125) in Chromium via
page.route: toggletips open and close cleanly instead of throwing SyntaxError/TypeError."""

from __future__ import annotations

import pytest

from what_to_id import page_nav

ORIGIN = "https://example.test/"


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_explain_toggletip_works_without_popover_api(browser):
    html = (
        "<!doctype html><html><head><script>"
        "delete HTMLElement.prototype.showPopover;"
        "delete HTMLElement.prototype.hidePopover;"
        "const _m = Element.prototype.matches;"
        "Element.prototype.matches = function(s) {"
        "  if (s.includes(':popover-open')) throw new DOMException('bad', 'SyntaxError');"
        "  return _m.call(this, s);"
        "};"
        "</script></head><body>"
        f"{page_nav.explain('Canada')}"
        '<main><span id="t" data-explain="needs-id">Needs ID</span></main>'
        "</body></html>"
    )
    ctx = browser.new_context()
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.abort())
    page.route(ORIGIN + "p.html", lambda r: r.fulfill(body=html, content_type="text/html"))
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    page.click("#t")
    assert not page.locator("#explain-pop").is_hidden()
    assert "still needs an ID" in page.text_content("#explain-pop")
    page.keyboard.press("Escape")
    assert page.locator("#explain-pop").is_hidden()
    assert errors == [], errors
    ctx.close()
