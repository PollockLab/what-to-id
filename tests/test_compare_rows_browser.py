"""What the compare panel's rows say: the name Copy and Identify take, the label beside a
look-alike, the range maps before their file is read, and a summary free of Wikipedia's notices."""

import json

import pytest

from . import test_embeddings_browser as eb
from . import test_identify_browser as ib
from . import test_identify_compare_browser as cb
from . import test_identify_ranges_browser as rb

browser = ib.browser
site = rb.site
COPIED = "navigator.clipboard.writeText = t => { window.copied = t; return Promise.resolve(); }"


def names(page):
    return page.locator("#cprefs .cpref h3").all_inner_texts()


def test_copy_and_identify_take_the_picked_rows_name(browser, site):
    page = cb.open_compare(browser, site)
    page.evaluate(COPIED + "; window.open = () => null")
    page.evaluate("document.querySelector('#grid .card.cur a.btn').removeAttribute('href')")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    assert page.locator("#cpc .copy").get_attribute("aria-label") == "Copy Sim 902"
    page.keyboard.press("c")
    assert page.evaluate("copied") == "Sim 902"
    page.evaluate("window.copied = ''")
    page.click("#cpo")
    page.wait_for_function("copied === 'Sim 902'")
    page.locator('#grid .card[data-id="2000"] .car').click()
    page.wait_for_function("document.querySelector('#cpc .copy').ariaLabel === 'Copy Taxon 1'")
    assert page.errors == []


def test_a_look_alikes_card_shows_its_label_second(browser, site):
    page = rb.opened(browser, site, "#lvl=5&kind=2")
    page.locator('#grid .card[data-id="5000"] .car').click()  # Taxon 4, looks like Bombus a
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length > 1")
    got = names(page)
    assert got[0] == "Look-alike Bombus a" and got[1].startswith("Label Taxon 4")
    assert sum("Taxon 4" in n for n in got) == 1
    assert page.locator("#cprefs .cpref").nth(1).locator("canvas").is_visible()  # and its map


def test_maps_not_read_yet_are_offered_not_denied(browser, site):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.errors, held = [], []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    eb.stub_inat(page, None)
    look = {"results": [{"count": 5, "taxon": {"id": 901, "name": "Sim 901"}}]}
    page.route("**/similar_species*", lambda r: r.fulfill(json=look, headers=cb.CORS))
    page.route(eb.POOL_FILE, lambda r: held.append(r))
    page.goto(f"{site}/identify.html#lvl=1")
    page.locator('#grid .card[data-id="1000"] .ph').click()
    cap = page.locator("#cprefs .cpref .cpmapcap").first
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref').length === 2")
    assert cap.inner_text() == "Show range maps" and not held
    cap.click()
    assert cap.inner_text() == "Loading range maps…"
    page.keyboard.press("ArrowDown")  # the keys still reach the panel
    assert names(page)[1] == "Confused with Sim 901"
    page.wait_for_function("document.querySelectorAll('#cprefs .cpref')[1].matches('.on')")
    eb.land(page, held)
    page.wait_for_function(
        "/^Record (in|outside) range$/.test(document.querySelector('.cpmapcap').textContent)"
    )
    assert page.locator('#cpobs[data-id="1000"]').count() and page.errors == []
    assert page.locator("#cprefs .cpref").nth(1).get_attribute("aria-current") == "true"
    assert page.locator("#cpc .copy").get_attribute("aria-label") == "Copy Sim 901"


def test_records_that_fail_offer_the_maps_again(browser, site):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    eb.stub_inat(page, None)
    page.route(eb.POOL_FILE, lambda r: r.abort())
    page.goto(f"{site}/identify.html#lvl=1")
    page.locator('#grid .card[data-id="1000"] .ph').click()
    page.locator("#cprefs .cpmap-btn:enabled").first.click()
    page.wait_for_selector("#retry:not([hidden])", state="attached")
    assert page.locator("#cprefs .cpmap-btn:enabled").first.inner_text() == "Show range maps"


STUB = "Cet article est une ébauche concernant la flore."
REAL = "Viola blanda est une espèce de plante de la famille des Violaceae."


@pytest.mark.parametrize(
    ("summary", "want"),
    [
        (STUB, None),
        ("Genre", None),
        ("<i>Viola blanda</i>", None),
        (
            "Vous pouvez partager vos connaissances en l’améliorant (comment\xa0?) selon les "
            "recommandations du projet botanique.",
            None,
        ),
        (f"<style>.a{{b:c}}</style>.mw-parser-output h1 #s{{display:block}}{REAL} Suite.", REAL),
        (f"{STUB} {REAL}", REAL),
        (
            "Betula papyrifera var. cordifolia est un arbre. Suite.",
            "Betula papyrifera var. cordifolia est un arbre.",
        ),
        (
            "Mentha canadensis (syn. M. arvensis) is a mint. More.",
            "Mentha canadensis (syn. M. arvensis) is a mint.",
        ),
        ("Acraspis is a genus of wasps, comprising the following species:",) * 2,
        ("Feathery " * 20, "Feathery " * 14 + "Feathery…"),
    ],
)
def test_a_summary_is_a_sentence_about_the_species(browser, site, summary, want):
    page = browser.new_page()
    page.goto(f"{site}/identify.html#lvl=1")
    page.wait_for_function("!!window.IdentifyRefs")
    got = page.evaluate(f"IdentifyRefs.gist({json.dumps(summary)})")
    assert (got and got[0]) == want
