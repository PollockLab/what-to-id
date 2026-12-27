"""Browser tests for Popover API fallback in Identify and ?theme= pinning in map/Where."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1] / "src" / "what_to_id"
SHELL_CSS = (ROOT / "identify_assets" / "identify_shell.css").read_text()
SHELL_JS = (ROOT / "identify_assets" / "identify_shell.js").read_text()
WHERE_JS = (ROOT / "identify_assets" / "identify_where.js").read_text()
MAP_FILTER_JS = (ROOT / "map_assets" / "map_filter.js").read_text()
MAP_HTML = (ROOT / "map_assets" / "map.html").read_text()
EMB_HTML = (ROOT / "embeddings_assets" / "embeddings.html").read_text()
ORIGIN = "https://example.test/"


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_sort_and_names_popovers_work_without_popover_api(browser):
    html = (
        f"<!doctype html><style>{SHELL_CSS}</style>"
        '<div id="cap">12 records</div><b id="count"></b>'
        '<div id="status"></div><div id="none" hidden></div>'
        '<div id="grid"></div><div id="batch"></div>'
        '<div id="usrbox" hidden></div><div id="uload"></div>'
        '<div id="tabs"></div><div id="qchips"></div><div id="qrow"></div>'
        '<div id="kind"></div><div id="bar"></div><div id="showall"></div>'
        '<div id="intro"><p></p></div>'
        '<button id="helpb" type="button">About</button><a id="skipph" href="#grid">Skip</a>'
        '<dialog id="bsheet" class="sheet"><div class="sbody"></div>'
        '<div class="sfoot"><span></span></div></dialog>'
        '<button type="button" id="sortb" class="qchip" popovertarget="sortpop">'
        "Prioritize <span>v</span></button>"
        '<button type="button" id="setb" class="qchip" popovertarget="setpop">'
        "Names <span>v</span></button>"
        '<div id="sortpop" popover class="pop sortpop">'
        '<button id="pshow" type="button">Show</button></div>'
        '<div id="setpop" popover class="pop setpop"><p>Options</p></div>'
        '<button id="outside" type="button">Outside</button>'
        "<script>window.I18N={raw:el=>el?el.textContent:''};</script>"
        f"<script>{SHELL_JS}</script>"
    )
    ctx = browser.new_context()
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.add_init_script(
        "delete HTMLElement.prototype.showPopover; delete HTMLElement.prototype.hidePopover;"
    )
    page.route("**/*", lambda r: r.abort())
    page.route(ORIGIN + "p.html", lambda r: r.fulfill(body=html, content_type="text/html"))
    page.goto(ORIGIN + "p.html", wait_until="domcontentloaded")

    assert page.locator("#sortpop").is_hidden()
    assert page.locator("#setpop").is_hidden()

    # Open Prioritize, then open Names (closes Prioritize), then Escape returns focus to #setb.
    page.locator("#sortb").click()
    assert page.locator("#sortpop").is_visible()
    page.locator("#setb").click()
    assert page.locator("#sortpop").is_hidden()
    assert page.locator("#setpop").is_visible()
    page.keyboard.press("Escape")
    assert page.locator("#setpop").is_hidden()
    assert page.evaluate("document.activeElement.id") == "setb"

    # Re-open Prioritize and close via #pshow, then re-open and close via outside click.
    page.locator("#sortb").click()
    assert page.locator("#sortpop").is_visible()
    page.locator("#pshow").click()
    assert page.locator("#sortpop").is_hidden()
    page.locator("#sortb").click()
    page.locator("#outside").click()
    assert page.locator("#sortpop").is_hidden()
    assert errors == []
    ctx.close()


def test_theme_query_pins_map_embeddings_and_where_iframe(browser):
    assert "MapFilter.dark()" in (ROOT / "map_assets" / "map.js").read_text()
    assert "MapFilter.dark()" in (ROOT / "map_assets" / "map_sdm.js").read_text()
    assert "MapFilter.dark()" in (ROOT / "embeddings_assets" / "embeddings_app.js").read_text()
    assert "dataset.theme=t[1]" in MAP_HTML and "dataset.theme=t[1]" in EMB_HTML
    split_html = (ROOT / "embeddings_assets" / "split.html").read_text()
    tree_html = (ROOT / "tree_assets" / "tree.html").read_text()
    assert "dataset.theme=t[1]" in split_html and "dataset.theme=t[1]" in tree_html
    assert "'&theme='+th" in split_html

    # Verify in a dark-scheme Chromium context that ?theme=light makes MapFilter.dark() false
    # and IdentifyWhere propagates &theme=light into the map iframe src.
    theme_init = (
        "(function(){var t=/[?&]theme=(light|dark)\\b/.exec(location.search);"
        "if(t)document.documentElement.dataset.theme=t[1];})();"
    )
    html = (
        f"<!doctype html><script>{theme_init}window.I18N={{lang:'fr'}};</script>"
        f"<script>{MAP_FILTER_JS}</script><script>{WHERE_JS}</script>"
        '<div id="wbox"><button id="wexp" type="button">Expand</button></div>'
    )
    ctx = browser.new_context(color_scheme="dark")
    page = ctx.new_page()
    page.route("**/*", lambda r: r.abort())
    page.route(ORIGIN + "p.html*", lambda r: r.fulfill(body=html, content_type="text/html"))
    page.route(ORIGIN + "map.html*", lambda r: r.fulfill(body="ok", content_type="text/html"))
    page.goto(ORIGIN + "p.html?theme=light", wait_until="domcontentloaded")
    got = page.evaluate("""() => {
      const dark = MapFilter.dark();
      const w = IdentifyWhere({
        box: document.getElementById('wbox'),
        url: 'https://example.test/map.html',
        key: () => '', set: () => {}, done: () => {}, leave: () => {}, record: () => {},
      });
      w.show();
      return {dark, src: document.querySelector('#wbox iframe').src};
    }""")
    assert got["dark"] is False
    assert "lang=fr&theme=light" in got["src"]
    ctx.close()
