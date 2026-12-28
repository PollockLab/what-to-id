"""The shared site header: one current page, only built pages, a skip link that keeps the hash."""

import re
from pathlib import Path

import pytest

from what_to_id import page_nav
from what_to_id.page_nav import BLITZ, CSS, PAGES, SITE, nav

FORBIDDEN = ("similarity", "novelty", "surprise", "recency", "gap first", "gap_first")


def _links(html):
    return re.findall(r"<a href=\"([^\"]+)\"([^>]*)>", html.split("<nav", 1)[1])


@pytest.mark.parametrize("current", [page for page, _ in PAGES])
def test_exactly_one_current_page(current):
    html = nav(current)
    assert html.count('aria-current="page"') == 1
    assert re.search(rf'href="{current}" aria-current="page"', html)


def test_explore_header_carries_the_page_links_in_place_of_the_switcher():
    html = nav("explore.html", extra="<i id=bar></i>", menu=True)
    assert 'class="site-nav"' not in html and 'id="hmbtn"' in html
    assert html.index("id=bar") < html.index('id="hmbtn"')  # the bar, then the links at the end
    assert 'href="terms.html"' in html and 'href="explore.html"' not in html
    # the views come before the help, and the list shows without the button from 900 px
    assert (
        html.index('href="confusion.html"')
        < html.index('href="predation.html"')
        < html.index('href="terms.html"')
    )
    # Identify is built before the Food web page, so the menu probes for it rather than skipping it
    assert 'href="predation.html" data-drop' in page_nav.help_bar()
    assert "@media (min-width:900px){.hm>button{display:none}" in page_nav.HELP_CSS


def test_a_help_menu_header_leaves_out_its_own_page():
    html = nav("terms.html", menu=True)
    assert 'href="terms.html"' not in html
    assert 'href="confusion.html"' in html and 'href="explore.html"' in html


def test_a_menu_header_keeps_canada_on_a_phone_as_identify_does():
    # beside the Menu button alone there is room; the switcher's header and BC's stay as they were
    assert "site-bc site-ca" in nav("explore.html", menu=True, region="Canada")
    assert "site-ca" not in nav("explore.html", menu=True) + nav("terms.html", region="Canada")
    assert ".site-bc:not(.site-ca){display:none}" in page_nav.CSS


@pytest.mark.parametrize(
    "current", ["explore.html", "map.html", "embeddings.html", "tree.html", "search.html"]
)
def test_the_pages_inside_explore_mark_identify(current):
    html = nav(current)
    assert html.count('aria-current="page"') == 1
    assert re.search(r'href="identify.html" aria-current="page"', html)
    assert "Photo space<" not in html and ">Map<" not in html and ">Taxonomy<" not in html


def test_the_tabs_are_identify_look_alikes_predation_pollination_leaderboard_and_methods():
    assert [label for _, label in PAGES] == [
        "Identify",
        "Confused pairs",
        "Predation",
        "Pollination",
        "Leaderboard",
        "How it works",
    ]
    assert "study.html" not in nav("identify.html")
    assert ">openbiodiversity.ca" in nav("identify.html")
    assert "Where to Blitz" not in nav("identify.html")


def test_available_drops_pages_that_were_not_built():
    # without the split page the Identify tab opens the map
    html = nav("map.html", {"terms.html", "map.html"})
    hrefs = [h for h, _ in _links(html)]
    assert hrefs == ["map.html", "terms.html"]
    assert SITE[0] in html
    # the page you are on stays even when the set forgets it
    assert 'href="confusion.html" aria-current="page"' in nav("confusion.html", {"terms.html"})


def test_unknown_availability_is_probed_by_the_page():
    assert '"Views" data-probe' in nav("terms.html")
    assert '"Views" data-probe' not in nav("terms.html", {"terms.html"})


def test_external_link_opens_a_new_tab_and_says_so():
    link = re.search(
        rf'<a [^>]*href="{re.escape(SITE[0])}"[^>]*>.*?</a>', nav("map.html").split("<nav", 1)[1]
    ).group()
    assert 'target="_blank"' in link and 'rel="noopener"' in link
    assert '<img class="site-mark" src="data:image/png;base64,' in link and 'alt="">' in link
    assert SITE[1] in link and "<svg" in link and "opens in a new tab" in link


def test_skip_link_keeps_the_hash():
    link = re.search(r'<a class="site-skip"[^>]*>', nav("map.html")).group()
    assert "event.preventDefault()" in link and ".focus()" in link


def test_base_prefixes_the_links():
    html = nav("terms.html", base="https://x.test/app/")
    assert 'href="https://x.test/app/identify.html"' in html
    assert 'href="https://x.test/app/terms.html" aria-current="page"' in html


@pytest.mark.parametrize("root", ["true", ""])
def test_a_national_page_keeps_its_own_links_and_sends_the_rest_to_bc(monkeypatch, root):
    monkeypatch.setenv("ROOT_IS_CANADA", root)
    html = page_nav.bc_links(nav("explore.html", menu=True, region="Canada"))
    for page in page_nav.NATIONAL_PAGES - {"explore.html"}:
        assert f'href="{page}"' in html
    assert f'href="{page_nav.bc_base()}predation.html"' in html and "Predation</a>" in html
    assert html.count(" (BC)</a>") == (1 if root else 0)  # Confused pairs, until its page is built


def test_confused_pairs_is_canadas_only_where_its_page_was_built(monkeypatch):
    monkeypatch.setenv("ROOT_IS_CANADA", "true")
    html = page_nav.bc_links(nav("explore.html", menu=True, region="Canada"))
    assert 'href="bc/confusion.html"' in html and "Confused pairs (BC)</a>" in html
    monkeypatch.setenv("NATIONAL_CONFUSION", "true")
    html = page_nav.bc_links(nav("explore.html", menu=True, region="Canada"))
    assert 'href="confusion.html"' in html and "Confused pairs</a>" in html
    assert '"bc/confusion.html' not in html and "(BC)" not in html


def test_the_provinces_are_canadas_thirteen_with_their_inaturalist_places():
    from what_to_id.map_points import ADMIN1, PROVINCES

    assert len(PROVINCES) == 13 and tuple(PROVINCES) == ADMIN1
    assert PROVINCES["British Columbia"] == 7085 and len(set(PROVINCES.values())) == 13


def test_no_forbidden_words():
    low = (CSS + nav("map.html")).lower()
    assert not [w for w in FORBIDDEN if w in low]


def test_module_is_stdlib_only():
    src = Path(page_nav.__file__).read_text()
    # the glossary is plain data with no imports of its own
    assert not re.search(
        r"^\s*(import|from)\s+(numpy|pandas|what_to_id(?!\.glossary\b))", src, re.M
    )
    glossary = Path(page_nav.__file__).with_name("glossary.py").read_text()
    assert not re.search(r"^\s*(import|from)\s", glossary, re.M)


# --- in a browser ---

PAGE = "<!doctype html><style>%s</style><body>%s<main id=main-content>x</main>"


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as pw:
        try:
            instance = pw.chromium.launch()
        except Exception as error:
            pytest.skip(f"Chromium unavailable: {error}")
        yield instance
        instance.close()


def _open(browser, current, fragment=""):
    pg = browser.new_page()
    html = PAGE % (CSS, nav(current))
    pg.route("http://site.test/**", lambda r: r.fulfill(body=html, content_type="text/html"))
    pg.goto(f"http://site.test/{current}{fragment}")
    return pg


def _href(pg, view):
    pg.hover(f".site-nav [data-view={view}]")
    return pg.get_attribute(f".site-nav [data-view={view}]", "href")


def test_identify_tab_on_the_map_page_carries_the_record_and_the_selection(browser):
    pg = _open(
        browser, "map.html", "#record=42&groups=Insecta,-Aves&acc=100&at=9.5/49.123456/-123.987654"
    )
    assert pg.get_attribute(".site-nav [aria-current=page]", "href").startswith("identify.html")
    assert pg.locator(".site-nav a").first.bounding_box()["height"] >= 44
    assert _href(pg, "explore") == "identify.html#id=42&groups=Insecta,-Aves&acc=100"
    # replaceState fires no event: the next hover reads the new hash
    pg.evaluate("history.replaceState(null,'','#at=9.5/50.5/-120.25')")
    pg.hover(".site-nav a[href='terms.html']")  # the mouse moves, so the nav reads the hash again
    assert _href(pg, "explore") == "identify.html"


def test_identify_tab_carries_taxa_and_leaves_the_camera(browser):
    pg = _open(browser, "map.html", "#taxa=311249,-64615&months=6&area=abc&at=9/49/-123")
    assert _href(pg, "explore") == "identify.html#taxa=311249,-64615&months=6&area=abc"
    pg = _open(browser, "embeddings.html", "#groups=-Aves")
    assert _href(pg, "explore") == "identify.html#groups=-Aves"


def test_photo_search_identify_tab_opens_the_chosen_record(browser):
    pg = _open(browser, "search.html", "#id=7")
    assert _href(pg, "explore") == "identify.html#id=7"
    pg.focus(".site-skip")
    pg.keyboard.press("Enter")
    assert pg.evaluate("location.hash") == "#id=7"
    assert pg.evaluate("document.activeElement.id") == "main-content"


def test_identify_tab_falls_back_to_the_map_when_the_split_page_is_missing(browser):
    pg = browser.new_page()
    html = PAGE % (CSS, nav("map.html"))
    pg.route("http://site.test/map.html", lambda r: r.fulfill(body=html, content_type="text/html"))
    pg.route("http://site.test/identify.html", lambda r: r.fulfill(status=404, body=""))
    pg.route("http://site.test/search.html", lambda r: r.fulfill(status=404, body=""))
    pg.goto("http://site.test/map.html#groups=-Aves")
    # the fallback sets a bare href, then the debounced carry.js sweep appends the filters
    pg.wait_for_selector('.site-nav [aria-current=page][href="map.html#groups=-Aves"]')


def test_shell_is_one_short_row_on_a_phone(browser):
    pg = _open(browser, "map.html")
    pg.set_viewport_size({"width": 390, "height": 800})
    assert pg.locator(".site-shell").bounding_box()["height"] <= 56
    assert all(
        b["height"] >= 44
        for b in pg.locator(".site-nav a >> visible=true").evaluate_all(
            "els => els.map(e => e.getBoundingClientRect().toJSON())"
        )
    )
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390


def test_the_site_link_is_secondary_hidden_on_phones_and_where_to_blitz_stays_on_methods():
    from what_to_id import terms_page

    assert ".site-nav .ext{margin-left:auto" in CSS
    assert "@media (max-width:480px){.site-nav .ext{display:none}}" in CSS
    body = terms_page.render().split('<main id="main-content">', 1)[1]
    assert f'href="{BLITZ}"' in body and "Where to Blitz" in body


def test_footer_shows_the_build_sha_and_date(monkeypatch):
    monkeypatch.setenv("GITHUB_SHA", "0123456789abcdef")
    sha, day = page_nav.build_info()
    assert sha == "0123456" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)
    assert f"<code>0123456</code>, {day}</footer>" in page_nav.footer()


def test_footer_without_git_or_ci_shows_the_date_alone(monkeypatch):
    monkeypatch.delenv("GITHUB_SHA", raising=False)

    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(page_nav.subprocess, "run", no_git)
    assert page_nav.build_info()[0] == ""
    assert "<code>" not in page_nav.footer() and "build, 20" in page_nav.footer()


def test_the_how_it_works_page_ends_with_the_footer(monkeypatch):
    from what_to_id import terms_page

    monkeypatch.setenv("GITHUB_SHA", "abcdef0123")
    assert "<code>abcdef0</code>" in terms_page.render().split("</main>")[1]


def test_share_link_is_the_record_with_the_page_hash_or_only_the_filters(browser):
    pg = _open(browser, "map.html", "#record=1&groups=Insecta&at=9/49/-123&q=owl")
    url = "http://site.test/map.html#"
    own = pg.evaluate("WtidCarry.shareUrl(['record=42'])")
    assert own == url + "record=42&groups=Insecta&at=9/49/-123&q=owl"
    # a page whose hash is a query (photo search) passes on only the shared filters
    assert pg.evaluate("WtidCarry.shareUrl(['id=42'],true)") == url + "id=42&groups=Insecta"


def test_share_button_copies_the_link_and_says_so(browser):
    ctx = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    html = PAGE % (CSS, nav("map.html"))
    # the clipboard is only there on a secure origin
    pg.route("https://site.test/**", lambda r: r.fulfill(body=html, content_type="text/html"))
    pg.goto("https://site.test/map.html#groups=Aves")
    pg.evaluate("""var b=document.createElement('button');b.id='sh';document.body.append(b);
      WtidCarry.share(b,function(){return ['record=7'];})""")
    pg.click("#sh")
    pg.wait_for_function("document.getElementById('sh').title==='Link copied'")
    assert (
        pg.evaluate("navigator.clipboard.readText()")
        == "https://site.test/map.html#record=7&groups=Aves"
    )
    ctx.close()


def test_parent_site_switcher_shows_standalone_and_hides_when_embedded_or_framed(browser):
    css = f"{CSS}\n{page_nav.HELP_CSS}"
    standalone = (
        "<!doctype html><html lang=en><head><script>"
        "if(/[?&]embed=1/.test(location.search))document.documentElement.classList.add('embed');"
        f"</script><style>{css}</style></head>"
        f"<body>{page_nav.help_bar(region='Canada')}<main id=main-content>x</main></body></html>"
    )
    explore = (
        f"<!doctype html><html lang=en><style>{css}</style><body>"
        f"{nav('explore.html', menu=True, region='Canada')}"
        "<main id=main-content>x</main></body></html>"
    )
    terms = (
        f"<!doctype html><html lang=en><style>{css}</style><body>"
        f"{nav('terms.html', region='Canada')}"
        "<main id=main-content>x</main></body></html>"
    )
    host = (
        '<!doctype html><body><iframe id="f1" src="http://site.test/identify.html?embed=1"></iframe>'
        '<iframe id="f2" src="http://site.test/identify.html"></iframe>'
        '<iframe id="f3" src="http://site.test/explore.html"></iframe>'
        '<iframe id="f4" src="http://site.test/terms.html"></iframe></body>'
    )

    def serve(pg):
        def route(r):
            u = r.request.url
            body = (
                host
                if "host.html" in u
                else explore
                if "explore.html" in u
                else terms
                if "terms.html" in u
                else standalone
            )
            r.fulfill(body=body, content_type="text/html")

        pg.route("http://site.test/**", route)

    pg = browser.new_page(viewport={"width": 1280, "height": 600})
    serve(pg)
    pg.goto("http://site.test/identify.html")
    btn = pg.locator(".site-up-a")
    assert btn.is_visible() and btn.get_attribute("href") == SITE[0]
    assert btn.get_attribute("target") is None
    # the leading arrow aligns optically flush with the wordmark below
    assert (
        abs(
            pg.locator(".site-up-a svg").bounding_box()["x"]
            - pg.locator(".site-brand").bounding_box()["x"]
        )
        <= 1
    )
    assert pg.locator(".site-up").bounding_box()["height"] <= 34
    # carries the chosen language to openbiodiversity.ca
    pg.evaluate("document.documentElement.lang = 'fr'")
    pg.wait_for_function(
        "document.querySelector('.site-up-a').getAttribute('href').endsWith('?lang=fr')"
    )
    pg.goto("http://site.test/identify.html?lang=en")
    assert pg.locator(".site-up-a").get_attribute("href") == f"{SITE[0]}?lang=en"
    # phone: still visible and fits without horizontal overflow
    pg.set_viewport_size({"width": 390, "height": 800})
    assert pg.locator(".site-up-a").is_visible()
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390
    # secondary pages (terms.html): desktop uses .site-nav .ext, phones hand off to .site-up--m
    pg.set_viewport_size({"width": 1280, "height": 600})
    pg.goto("http://site.test/terms.html")
    assert pg.locator(".site-nav .ext").is_visible() and not pg.locator(".site-up").is_visible()
    pg.set_viewport_size({"width": 390, "height": 800})
    assert not pg.locator(".site-nav .ext").is_visible() and pg.locator(".site-up-a").is_visible()
    assert pg.evaluate("document.documentElement.scrollWidth") <= 390
    # embedded (?embed=1) hides the switcher
    pg.set_viewport_size({"width": 1280, "height": 600})
    pg.goto("http://site.test/identify.html?embed=1")
    assert not pg.locator(".site-up").is_visible()
    # framed inside a host page hides every parent-site link even without ?embed=1
    pg.goto("http://site.test/host.html")
    for fid in ("#f1", "#f2", "#f3", "#f4"):
        pg.frame_locator(fid).locator("#main-content").wait_for()
        assert not pg.frame_locator(fid).locator(".site-up").is_visible(), fid
    assert not pg.frame_locator("#f4").locator(".site-nav .ext").is_visible()
    pg.close()


def test_cross_origin_framed_identify_opens_explore_links_in_new_tab(browser):
    from what_to_id import page_identify

    html = page_identify.render(has_map=True, levelled=True)
    host = (
        '<!doctype html><body><iframe id="f" '
        'src="http://id.site.test/identify.html?embed=1"></iframe></body>'
    )
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))

    def route(r):
        u = r.request.url
        if "parent.test" in u:
            r.fulfill(body=host, content_type="text/html")
        elif u.endswith("explore.html"):
            r.fulfill(status=200, body="ok")
        elif "identify.html" in u:
            r.fulfill(body=html, content_type="text/html")
        else:
            r.abort()

    pg.route("**/*", route)
    pg.goto("http://id.site.test/identify.html")
    pg.wait_for_selector("#xmap", state="attached")
    assert pg.locator("#xmap").get_attribute("target") is None
    assert pg.locator("#xtree").get_attribute("target") is None
    # cross-origin parent (like openbiodiversity.ca/#identify): Explore links open in a new tab
    pg.goto("http://parent.test/index.html")
    fr = pg.frame_locator("#f")
    fr.locator("#xmap").wait_for(state="attached")
    assert fr.locator("#xmap").get_attribute("target") == "_blank"
    assert fr.locator("#xmap").get_attribute("rel") == "noopener"
    assert fr.locator("#xtree").get_attribute("target") == "_blank"
    assert not fr.locator(".site-up").is_visible()
    assert errors == []
    pg.close()
