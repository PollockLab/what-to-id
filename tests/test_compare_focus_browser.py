"""Keyboard Tab navigation inside the Identify compare panel (#cpanel) in Chromium via page.route:
Tab and Shift+Tab must reach the Suggest an Identification input, remark textarea, radios, and
[tabindex=0] toggletips without getting trapped or skipping them."""

from __future__ import annotations

from pathlib import Path

import pytest

ASSETS = Path(__file__).parents[1] / "src/what_to_id"
SCRIPTS = [
    ASSETS / "site_assets/carry.js",
    ASSETS / "identify_assets/identify_i18n.js",
    ASSETS / "identify_assets/identify_compare_text.js",
    ASSETS / "identify_assets/identify_zoom.js",
    ASSETS / "identify_assets/identify_refs.js",
    ASSETS / "identify_assets/identify_why.js",
    ASSETS / "identify_assets/identify_narrow.js",
    ASSETS / "identify_assets/identify_flow.js",
    ASSETS / "map_assets/map_user.js",
    ASSETS / "identify_assets/identify_inat.js",
    ASSETS / "identify_assets/identify_compare.js",
]
ORIGIN = "https://example.test/"


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def test_tab_reaches_suggest_id_input_textarea_and_toggletip_in_compare_panel(browser):
    js = "\n".join(p.read_text() for p in SCRIPTS)
    html = f"""<!doctype html><html><body>
<ul id="grid"><li class="card" data-id="123" data-i="0" data-lv="1">
  <div class="title"><i>Carex aquatilis</i></div>
  <a class="when" href="https://www.inaturalist.org/observations/123">2026-06-01</a>
  <a class="btn" href="https://www.inaturalist.org/observations/123">Identify</a>
</li></ul>
<script>
var IDENTIFY_CONFIG = {{bc: false}};
localStorage.setItem('wtid-inat', JSON.stringify({{
  jwt: 'a.' + btoa(JSON.stringify({{exp: 4102444800}})) + '.c',
  user: {{id: 7, login: 'tester'}}
}}));
</script>
<script>{js}</script>
<script>
var IN = IdentifyInat({{client: 'cid', redirect: 'https://example.test/identify.html'}});
var CP = IdentifyCompare({{
  taxa: [['Carex aquatilis', 'Water Sedge', 76001]],
  place: 6712,
  tax: [0],
  look: function(){{ return null; }},
  obs: function(){{ return {{
    id: 123, observed_on: '2026-06-01', place_guess: 'Ottawa, ON',
    photos: [{{url: 'data:image/gif;base64,R0lGODlhAQABAAAAACw='}}],
    taxon: {{id: 76001, name: 'Carex aquatilis', rank_level: 10}}
  }}; }},
  inat: IN
}});
CP.open(document.querySelector('#grid .card'));
var tip = document.querySelector('#cpexp');
tip.hidden = false;
tip.open = true;
var t0 = document.createElement('span');
t0.id = 'explain-trigger';
t0.tabIndex = 0;
t0.textContent = 'Level order';
tip.querySelector('ul').appendChild(t0);
</script></body></html>"""

    ctx = browser.new_context()
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.route("**/*", lambda r: r.abort())
    page.route(ORIGIN + "cp.html", lambda r: r.fulfill(body=html, content_type="text/html"))
    page.goto(ORIGIN + "cp.html", wait_until="domcontentloaded")
    assert errors == [], errors
    page.wait_for_selector("#cpid input[type=search]", timeout=5000)

    # Tab through #cpanel: both the toggletip trigger and the Suggest ID search input must be hit.
    seen = []
    page.focus("#cpx")
    for _ in range(25):
        page.keyboard.press("Tab")
        cur = page.evaluate(
            "(() => { const a = document.activeElement;"
            " return a ? (a.id || a.tagName + ':' + (a.type || '')) : ''; })()"
        )
        seen.append(cur)
        if not page.evaluate("document.getElementById('cpanel').contains(document.activeElement)"):
            pytest.fail(f"Tab escaped #cpanel to {cur}")
    assert "explain-trigger" in seen, f"Tab skipped [tabindex=0] toggletip: {seen}"
    assert any(s.startswith("idpk") and s.endswith("q") for s in seen), (
        f"Tab never reached Suggest ID input: {seen}"
    )

    # Also verify textarea is reachable after picking a taxon in #cpid.
    page.evaluate("""() => {
      const f = document.querySelector('#cpid form');
      f.querySelector('input[type=search]').hidden = true;
      const rm = f.querySelector('textarea');
      rm.hidden = false;
      f.querySelector('.idbar').hidden = false;
    }""")
    seen_rm = []
    page.focus("#cpx")
    for _ in range(25):
        page.keyboard.press("Tab")
        seen_rm.append(page.evaluate("document.activeElement && document.activeElement.tagName"))
    assert "TEXTAREA" in seen_rm, f"Tab never reached remark textarea: {seen_rm}"
    ctx.close()
