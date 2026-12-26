"""Identify when the records do not load, and the keyboard's way past the filters."""

import re

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_national_first_browser as nf

browser = eb.browser
national = nf.national

SHOWN = "document.getElementById('count').textContent"
FAILED = {
    "en": "Could not load the records. Check your connection, or retry in a few minutes.",
    "fr": "Impossible de charger les observations. "
    "Vérifiez votre connexion ou réessayez dans quelques minutes.",
}


def landed(browser, base, lang="en", width=390):
    page = browser.new_page(viewport={"width": width, "height": 844})
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    page.goto(f"{base}/identify.html?lang={lang}")
    page.wait_for_selector("#grid .card .ph img")
    return page


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_a_failed_download_says_what_to_do_and_retry_loads_the_records(browser, national, lang):
    page = landed(browser, national[0], lang)
    cards = page.locator("#grid .card").count()
    page.route(eb.POOL_FILE, lambda r: r.abort())
    assert page.locator("#retry").is_hidden()
    page.click(".cat.more")
    page.wait_for_selector("#retry:visible")
    assert FAILED[lang] in page.evaluate(SHOWN)
    # read whole, on a phone too, with the cards still there
    assert page.eval_on_selector("#count", "e => e.scrollWidth <= e.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.locator("#grid .card").count() == cards
    page.unroute(eb.POOL_FILE)
    page.click("#retry")
    page.wait_for_function("window.__identify && __identify.ids().length > 0")
    page.wait_for_function(f"!{SHOWN}.includes({FAILED[lang]!r})")
    assert page.locator("#retry").is_hidden() and page.errors == []


def test_the_count_of_the_first_cards_stays_while_the_records_load(browser, national):
    page = landed(browser, national[0], width=1280)
    count = re.match(r"[\d,]+ cards?", page.evaluate(SHOWN))[0]
    held = []
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.click("#bwhat")
    page.wait_for_selector("#count .ld")
    assert page.evaluate(SHOWN).startswith(count)
    eb.land(page, held)
    page.wait_for_function("!document.querySelector('#count .ld')")
    assert page.errors == []


def test_the_second_skip_link_goes_past_the_filters_to_the_first_card(browser, national):
    page = landed(browser, national[0], width=1280)
    page.focus("#skipph")
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement === document.querySelector('#grid .card')")
    assert page.errors == []


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_the_header_is_one_row_on_a_laptop(browser, national, lang):
    page = landed(browser, national[0], lang, 1280)
    assert page.eval_on_selector(".appbar", "e => e.offsetHeight") <= 48


@pytest.mark.parametrize("width", [390, 1280])
def test_a_photo_countdown_does_not_move_the_cards(browser, national, width):
    page = landed(browser, national[0], width=width)
    top = "document.getElementById('grid').getBoundingClientRect().top"
    before = page.evaluate(top)
    page.evaluate(
        "document.getElementById('status').textContent ="
        " 'Could not load the photos. Trying again in 25 s.'"
    )
    page.wait_for_selector("#count .bad", state="attached")
    assert page.evaluate(top) == before


def test_a_long_species_name_is_read_whole_on_a_narrow_phone(browser, national):
    page = landed(browser, national[0], width=320)
    whole = page.eval_on_selector(
        "#grid .card .face .hl",
        "e => { e.textContent = 'Clavariadelphus truncatus'; e.style.width = '143px';"
        " return e.scrollHeight <= e.clientHeight && e.scrollWidth <= e.clientWidth; }",
    )
    assert whole and page.errors == []


def test_the_explained_terms_sit_inside_main(browser, national):
    page = landed(browser, national[0])
    said = "[...document.querySelectorAll('[id^=xd-]')].map(e => !!e.closest('main'))"
    assert set(page.evaluate(said)) == {True}
