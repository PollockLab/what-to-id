"""The Map and Leaderboard pages under ?lang=fr in Chromium: every line of text, title, aria-label
and placeholder the English page shows is French, and the English page keeps its own words."""

import pytest

from what_to_id import map_parks, page_leaderboard
from what_to_id.map_points import encode_points
from what_to_id.page_map import render_map

from . import foodweb_page
from . import test_embeddings_browser as eb
from . import test_leaderboard_browser as lb
from . import test_map_groups_browser as mg
from .embeddings_fixture import TREE, pool_frame

browser = eb.browser
CANADA = 6712  # the iNaturalist place of the national pages
# every string the page holds, shown or folded away: text outside scripts and species names, the
# attributes a reader meets, and the tab title
STRINGS = """() => { const out = new Set([document.title]), add = s => {
    s = (s || '').replace(/\\s+/g, ' ').trim(); if (/[A-Za-zÀ-ÿ]{2}/.test(s)) out.add(s); };
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n; (n = w.nextNode());)
    if (!n.parentElement.closest('script,style,i,.com,.cn')) add(n.nodeValue);
  for (const e of document.querySelectorAll('[title],[aria-label],[placeholder]'))
    for (const a of ['title', 'aria-label', 'placeholder']) add(e.getAttribute(a));
  return [...out]; }"""
# the same in both languages: names, units and data
SHARED = {
    "What to ID",
    "· Canada",
    "Canada",
    "Pages",
    "Menu",
    "iNaturalist",
    "Bryophytes",
    "Lichens",
    "Dates",
    "1 km",
    "100 m",
    "10 m",
    "openbiodiversity.ca",
    "ID the Gap",
    "Identifier",  # the French for the Identify link, and the English column of people
    "ann",
    "bea",
    "cy",
    "a_very_long_login_name_indeed",
    "Français",  # the language links
    "English",
}
OPTIONS = "[...document.querySelectorAll('select option')].map(o => o.text)"  # provinces
MAP_EN = {
    "Records that need an ID in Canada",
    "In view",
    "All of Canada",
    "Left Needs ID",
    "Identify these",
    "Province or territory",
    "Groups",
    "All groups",
    "Birds",
    "Show only",
    "Location accuracy",
    "Observed",
    "Uploaded",
    "Last 12 months",
    "Any month",
    "Draw",
    "Find parks",
}
BOARD_EN = {
    "Leaderboard: What to ID next",
    "Identifier leaderboard",
    "Period",
    "All time",
    "Backlog only",
    "Find an identifier",
    "Improving",
    "Agreeing",
    "Sign in",
}


def strings(page, url, ready):
    page.goto(url)
    page.wait_for_function(ready)
    page.wait_for_timeout(300)  # the French pass runs on a mutation observer
    return set(page.evaluate(STRINGS)), page.evaluate("document.documentElement.lang")


def both(page, url, ready, own):
    """The page's strings in French, after checking the English ones and what the two share."""
    en, lang = strings(page, url, ready)
    assert lang == "en" and own <= en
    fr, lang = strings(page, url + "&lang=fr", ready)
    assert lang == "fr" and not own & fr
    assert en & fr - set(page.evaluate(OPTIONS)) <= SHARED
    return fr


@pytest.fixture
def page(browser):
    p = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.add_init_script("localStorage.setItem('wtid-lang', 'en')")  # only the address asks for French
    p.route("**/*goatcounter*/**", lambda r: r.abort())
    yield p
    assert errors == []
    p.close()


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    root = tmp_path_factory.mktemp("fr-pages")
    pool = pool_frame(range(1, 301))
    pool["iconic_taxon"] = [g for g, n in mg.SIZES.items() for _ in range(n)]
    blobs, meta = encode_points(pool, TREE)
    for name, blob in blobs.items():
        (root / name).write_bytes(blob)
    (root / map_parks.PARKS_NAME).write_bytes(map_parks.parks_blob(bc=False))
    (root / "map.html").write_text(render_map(meta, freeze=None, place_id=CANADA))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(page_leaderboard, "PLACE_ID", CANADA)
        (root / page_leaderboard.PAGE_NAME).write_text(page_leaderboard.render(gap=0))
    yield from foodweb_page.serve(root, "")


MAP_READY = "!!document.querySelector('#groups .gc')?.textContent"  # false until the chip exists
BOARD_READY = "document.querySelectorAll('#rows tr').length>=4 && !/…/.test(rows.textContent)"


def stub(page):
    """The map's library and iNaturalist, neither reached."""
    page.route(
        "https://unpkg.com/**",
        lambda r: r.fulfill(
            body=mg.STUB if r.request.url.endswith(".js") else "", content_type="text/javascript"
        ),
    )
    page.route("https://api.inaturalist.org/**", lambda r: r.fulfill(json={"results": []}))


@pytest.mark.parametrize("form", ["standalone=1", "embed=1", "embed=1&bare=1"])
def test_the_map_is_french_in_every_form_and_english_keeps_its_words(page, site, form):
    stub(page)
    fr = both(page, site + "map.html?" + form, MAP_READY, MAP_EN)
    assert {"Observations à identifier au Canada", "Oiseaux", "Dans la vue", "Tracer"} <= fr
    assert "300 sur 300 observations" in fr


def test_the_leaderboard_is_french_with_a_row_open_and_english_keeps_its_words(page, site):
    lb.route(page, [])
    board = site + page_leaderboard.PAGE_NAME + "?user=cy"
    ready = BOARD_READY
    fr = both(page, board, ready, BOARD_EN)
    assert {"Classement : quoi identifier ensuite", "Identificateur", "Amélioration"} <= fr
    page.locator("#rows tr").first.locator("td.x button.dt").click()
    page.wait_for_selector("tr.more .pl li")
    page.wait_for_timeout(300)
    opened = set(page.evaluate(STRINGS))
    page.goto(board)
    page.wait_for_function(ready)
    page.locator("#rows tr").first.locator("td.x button.dt").click()
    page.wait_for_selector("tr.more .pl li")
    names = {"hal", "gus", "Megasporaceae", "Omus audouini", "Carex obnupta"}  # people and taxa
    names |= {"Sanicula crassicaulis", "Pacific Sanicle"}
    assert opened & set(page.evaluate(STRINGS)) - set(page.evaluate(OPTIONS)) <= SHARED | names


# a slow device draws a frame while the page is still being read: here a frame asked for before
# the language module exists runs at once, so the explanations are there at its first French pass
SLOW = """const raf = requestAnimationFrame;
  requestAnimationFrame = f => document.readyState === 'loading' && typeof I18N === 'undefined'
    ? (f(performance.now()), 0) : raf(f);"""


@pytest.mark.parametrize("name", ["map.html", page_leaderboard.PAGE_NAME])
def test_the_french_page_starts_on_a_slow_device(page, site, name):
    stub(page)
    lb.route(page, [])
    page.add_init_script(SLOW)
    page.goto(f"{site}{name}?standalone=1&lang=fr")
    page.wait_for_function(MAP_READY if name == "map.html" else BOARD_READY, timeout=10000)
    assert page.evaluate("I18N.lang") == "fr"


# titles and logins that begin with, or are, words the pages translate
TITLES = ["Open Bay Provincial Park", "Not Just Bugs of BC", "Birds of B.C. Parks", "Hide Beetle"]
LOGINS = ["today", "unknown", "drawn", "agreeing"]
# one element all data, one naming its data part among the page's own words, as the pages mark them
MARKED = """t => { const d = document.body.appendChild(document.createElement('div'));
  d.innerHTML = t.map(s => `<b data-raw title="${s}">${s}</b>` +
    `<span data-raw="${s}" aria-label="Remove ${s}">not ${s}</span>`).join('');
  return new Promise(r => setTimeout(() => r([...d.children].map(
    e => [e.textContent, e.title || e.getAttribute('aria-label')])), 300)); }"""


def test_names_on_the_french_map_stay_as_written(page, site):
    stub(page)
    page.goto(site + "map.html?standalone=1&lang=fr")
    page.wait_for_function(MAP_READY)
    plain = [*TITLES, "Only the first", "Fermer-To-the-Edge Park"]
    assert page.evaluate("t => t.map(s => I18N.tr(s))", plain) == plain  # the rules alone
    data = TITLES + LOGINS
    want = [x for s in data for x in ([s, s], ["sauf " + s, "Retirer " + s])]
    assert page.evaluate(MARKED, data) == want
    box = page.locator(".area input[role=combobox]").first
    names = {}
    for typed in ("close", "marine park"):  # the typed part is its own text node in each name
        box.fill(typed)
        page.wait_for_selector("[role=option]")
        page.wait_for_timeout(300)
        names[typed] = page.eval_on_selector_all(".anm", "e => e.map(x => x.textContent)")
    assert "Close-To-the-Edge Park" in names["close"]
    assert "Adams Lake Marine Park" in names["marine park"]


def test_logins_on_the_french_leaderboard_stay_as_written(page, site):
    lb.route(page, [], improving=lb.tally([(i, n, 9 - i) for i, n in enumerate(LOGINS)]))
    page.goto(site + page_leaderboard.PAGE_NAME + "?lang=fr")
    page.wait_for_function(BOARD_READY)
    page.wait_for_timeout(300)
    cells = "[...document.querySelectorAll('#rows tr')].map(r => r.cells[1].textContent.trim())"
    assert page.evaluate(cells) == LOGINS
    assert page.locator("#rows button.dt").first.get_attribute("aria-label") == "Détails pour today"


@pytest.mark.parametrize(
    ("locale", "stored", "query", "lang"),
    [("fr-CA", "", "", "fr"), ("en-CA", "fr", "", "fr"), ("fr-CA", "", "lang=en", "en")],
)
def test_the_language_is_the_address_then_the_choice_then_the_browser(
    browser, site, locale, stored, query, lang
):
    heads = {"en": "Records that need an ID in Canada", "fr": "Observations à identifier au Canada"}
    once = "if (%r && !sessionStorage.was) localStorage['wtid-lang'] = sessionStorage.was = %r"
    for name, ready in (("map.html", MAP_READY), (page_leaderboard.PAGE_NAME, BOARD_READY)):
        ctx = browser.new_context(locale=locale)  # each page starts from the same stored choice
        ctx.add_init_script(once % (stored, stored))  # an earlier visit's choice
        ctx.route("**/*goatcounter*/**", lambda r: r.abort())
        p = ctx.new_page()
        stub(p)
        if name != "map.html":
            lb.route(p, [])
        p.goto(f"{site}{name}?standalone=1&{query}")
        p.wait_for_function(ready)
        p.wait_for_timeout(300)
        assert p.evaluate("document.documentElement.lang") == lang
        assert name != "map.html" or p.inner_text("h1") == heads[lang]
        here = p.locator(".lng a[aria-current]")
        assert here.get_attribute("lang") == lang and here.get_attribute("href") is None
        other = "en" if lang == "fr" else "fr"
        with p.expect_navigation():  # the other link stores the choice and reloads
            p.locator(f".lng a[lang={other}]").click()
        assert p.evaluate("localStorage.getItem('wtid-lang')") == other
        ctx.close()
