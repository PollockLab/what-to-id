"""Canada's photo search and photo space (WHAT_TO_ID_PLACE_ID 6712) in Chromium, on the tiny index.

A phone (390 px) and a desktop (1280 px), English and French. No request leaves the machine: the
browser maps every other host to nothing and the iNaturalist API is stubbed.
"""

import functools
import http.server
import json
import os
import shutil
import threading

import pytest

from what_to_id import atlas_search_page, embeddings_page, split_page

from . import test_atlas_search_browser as sb
from . import test_embeddings_browser as eb

browser = eb.browser
VIEWS = [(w, lang) for w in (390, 1280) for lang in ("en", "fr")]
FITS = "document.documentElement.scrollWidth <= innerWidth"


@pytest.fixture(scope="module")
def canada(tmp_path_factory, bc_site):
    """The photo-space fixture site, its three photo pages rebuilt as map.yml's canada-map does."""
    bc, ref, *_ = bc_site
    root = tmp_path_factory.mktemp("canada") / "site"
    shutil.copytree(sb.SITE_ROOT[bc], root)
    sb.write_taxa(root / "atlas", ref)
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ROOT_IS_CANADA", "true")
        for module in (atlas_search_page, embeddings_page, split_page):
            mp.setattr(module, "PLACE_ID", 6712)
        atlas_search_page.build(root, data_url="atlas/")
        embeddings_page.build(root, data_url="atlas/")
        split_page.build(root, map_url="embeddings.html", data_url="atlas/")
    handler = functools.partial(sb.RangeHandler, directory=str(root))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", ref
    server.shutdown()


bc_site = eb.site


def visit(browser, canada, path, width, lang):
    base, ref = canada
    page = browser.new_page(viewport={"width": width, "height": 800})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    page.add_init_script(
        f"localStorage.setItem('wtid-lang', '{lang}'); window.AtlasEncoderOverride = {{encode: "
        f"async () => Float32Array.from({json.dumps(ref['queries'][0])})}};"
    )
    eb.stub_inat(page, None)
    page.goto(f"{base}/{path}")
    return page


def shot(page, name):
    """A picture for the eye, only where WTID_SHOTS names a folder (never in CI)."""
    if os.environ.get("WTID_SHOTS"):
        page.screenshot(path=os.path.join(os.environ["WTID_SHOTS"], name + ".png"))


@pytest.mark.parametrize("width,lang", VIEWS)
def test_the_search_page_says_canada_and_its_limit_and_finds_photos(browser, canada, width, lang):
    page = visit(browser, canada, "search.html#q=a+bird+eating+a+frog", width, lang)
    page.wait_for_selector(".card")
    intro = page.locator("p.sub").all_inner_texts()
    assert len(intro) == 1  # one language at a time
    words = {"en": ("Canadian", "since 2025"), "fr": ("du Canada", "depuis 2025")}[lang]
    assert all(w in intro[0] for w in words) and "British Columbia" not in intro[0]
    assert "Canada" in page.locator(".site-brand").text_content()  # narrow screens hide it
    assert page.locator("#confirmed").is_hidden()  # BC's look-alikes: the national index has none
    assert page.evaluate(FITS) and not page.errors
    shot(page, f"search-{width}-{lang}")
    page.close()


@pytest.mark.parametrize("width,lang", VIEWS)
def test_explore_has_the_photo_space_from_800_px_and_says_why_not_below(
    browser, canada, width, lang
):
    page = visit(browser, canada, "explore.html?view=space", width, lang)
    page.wait_for_selector("iframe")
    note, button = page.locator("#spnote"), page.locator(".seg [data-p=space]")
    if width < 800:
        assert button.is_hidden() and not page.locator("iframe#space").count()
        assert ("800 px" in note.inner_text()) and note.locator("span").count() == 1
        assert ("écran" in note.inner_text()) == (lang == "fr")
    else:
        assert button.is_visible() and page.locator("iframe#space").count() and note.is_hidden()
        frame = page.frame_locator("iframe#space")
        frame.locator("#info").click()
        said = {"en": "observed since 2025", "fr": "depuis 2025"}[lang]
        assert said in frame.locator("#honest").inner_text()
    page.click("#i")
    said = page.locator("#note").inner_text()
    assert ("only records observed since 2025" in said) == (lang == "en")
    assert ("que les observations faites depuis 2025" in said) == (lang == "fr")
    assert page.evaluate(FITS) and not page.errors
    shot(page, f"explore-{width}-{lang}")
    page.close()


def test_a_narrow_window_made_wide_shows_no_button_for_the_pane_it_dropped(browser, canada):
    page = visit(browser, canada, "explore.html", 390, "en")
    page.wait_for_selector("iframe")
    page.set_viewport_size({"width": 1280, "height": 800})
    page.wait_for_function("innerWidth === 1280")
    assert page.locator(".seg [data-p=map]").is_visible()
    assert not page.locator(".seg [data-p=space]:visible, iframe#space").count()
    assert not page.errors
    page.close()


def test_a_phone_that_did_not_ask_for_the_photo_space_gets_no_note(browser, canada):
    page = visit(browser, canada, "explore.html", 390, "en")
    page.wait_for_selector("iframe")
    assert page.locator("#spnote").is_hidden()
    page.close()
