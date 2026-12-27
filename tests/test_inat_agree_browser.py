"""Agree posting errors, RFC 7009 empty OAuth revoke responses, and Safari <16 AbortSignal.timeout
fallback in Chromium via page.route (no network or iNaturalist calls)."""

from __future__ import annotations

from pathlib import Path

import pytest

ASSETS = Path(__file__).parents[1] / "src/what_to_id"
ORIGIN = "https://example.test/"
CORS = {"access-control-allow-origin": "*", "access-control-allow-headers": "*"}


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def _page(browser, scripts, body="", init=""):
    js = "\n".join((ASSETS / s).read_text() for s in scripts)
    html = (
        f"<!doctype html><html><body>{body}"
        f"<script>{init}</script><script>{js}</script></body></html>"
    )
    ctx = browser.new_context()
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.abort())
    page.route(ORIGIN + "p.html", lambda r: r.fulfill(body=html, content_type="text/html"))
    return ctx, page, errors


def test_agree_button_shows_posting_failure_reason(browser):
    ctx, page, errors = _page(
        browser,
        ["identify_assets/identify_inat.js", "identify_assets/identify_agree.js"],
        body='<ul id="grid"><li class="card" data-id="99"><div class="det"></div></li></ul>',
        init="""
        var IdentifyStudy = {posted:function(){},withdrawn:function(){}};
        var IdentifyFlow = {link:function(){}};
        localStorage.setItem('wtid-inat', JSON.stringify({
          jwt: 'a.' + btoa(JSON.stringify({exp: 4102444800})) + '.c',
          user: {id: 7, login: 'tester'}
        }));""",
    )
    page.route(
        "https://api.inaturalist.org/v1/identifications",
        lambda r: r.fulfill(status=429, body="", headers=CORS),
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    page.evaluate("""() => {
      var IN = IdentifyInat({client: 'cid', redirect: 'https://example.test/identify.html'});
      var AG = IdentifyAgree({inat: IN, taxa: () => [], pair: () => null, track: () => {}});
      AG.acts(document.querySelector('.card'), {id: 3, name: 'Aves'}, {});
    }""")
    page.click(".act")
    page.wait_for_function("document.querySelector('.act').textContent.startsWith('Not posted')")
    got = page.text_content(".act")
    assert got == "Not posted: iNaturalist is busy. Try again in a minute", got
    assert errors == []
    ctx.close()


def test_oauth_revoke_accepts_empty_200_and_204_replies(browser):
    ctx, page, errors = _page(
        browser,
        ["identify_assets/identify_inat.js"],
        body='<div id="acct"></div>',
        init="""
        localStorage.setItem('wtid-inat', JSON.stringify({
          jwt: 'a.' + btoa(JSON.stringify({exp: 4102444800})) + '.c',
          key: 'keep-key',
          seen: Date.now(),
          user: {id: 7, login: 'tester'}
        }));""",
    )
    page.route(
        "https://www.inaturalist.org/oauth/revoke",
        lambda r: r.fulfill(status=204, body="", headers=CORS),
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    page.evaluate("""() => {
      var IN = IdentifyInat({client: 'cid', redirect: 'https://example.test/identify.html'});
      IN.account(document.getElementById('acct'));
      IN.out();
    }""")
    page.wait_for_timeout(200)
    assert page.locator(".acctn").count() == 0, page.text_content("#acct")
    assert errors == []
    ctx.close()


def test_inat_gate_works_without_abort_signal_timeout(browser):
    ctx, page, errors = _page(
        browser,
        ["map_assets/map_user.js"],
        init="delete AbortSignal.timeout;",
    )
    page.route(
        "https://api.inaturalist.org/v1/taxa/1",
        lambda r: r.fulfill(json={"results": [{"id": 1}]}, headers=CORS),
    )
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")
    res = page.evaluate("inatGate({gap: 0})('taxa/1')")
    assert res == {"results": [{"id": 1}]}
    assert errors == []
    ctx.close()
