"""The Taxonomy page in French, in Chromium: no English of its own is left."""

import re

import pytest

from what_to_id.glossary import GLOSSARY

from . import test_tree_browser as tb

browser, life_site = tb.browser, tb.life_site

# English words the page itself writes; taxon and common names are iNaturalist's and stay
ENGLISH = re.compile(
    r"\b(?:records?|need|needs|taxa|below|above|Open|Close|Focus|Show|Part of|Groups|Loading"
    r"|identifiers|Life|Order|Family|Genus|Kingdom|Phylum|more|only)\b"
)


@pytest.mark.parametrize("w", [390, 1280])
def test_the_page_follows_a_french_reader_and_keeps_the_names(browser, life_site, w):
    page = tb.open_tree(browser, life_site, w, 800, "?lang=fr#sel=0")
    assert page.evaluate("document.documentElement.lang") == "fr"
    seen = """() => [...document.querySelectorAll('header *, main, main *, nav *')]
      .flatMap(e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.data)
        .concat(['aria-label', 'title', 'placeholder'].map(a => e.getAttribute(a) || '')))
      .filter(s => s.trim())"""
    for step in ("root", "group"):
        if step == "group":
            page.locator("#outline [role=treeitem]").nth(1).click()
        page.wait_for_timeout(300)
        left = [s for s in page.evaluate(seen) if ENGLISH.search(s)]
        assert left == []
    assert page.inner_text("h1") == "Taxonomie" and page.title().startswith("Taxonomie")
    assert page.locator("#svg").get_attribute("aria-label").startswith("Arbre circulaire")
    if w > 1000:  # a phone opens on the outline, with no circle drawn
        assert "ordre" in page.locator("#svg .rk").all_text_contents()
    # every word the page explains has its explanation in French
    keys = page.eval_on_selector_all("[data-explain]", "e => e.map(x => x.dataset.explain)")
    assert "needs-id" in keys
    for key in set(keys):
        text = GLOSSARY[key][0]
        assert page.evaluate("t => I18N.tr(t)", text) != text, key
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert page.errors == []
    page.close()


def test_switching_language_by_keyboard_keeps_the_focus_on_the_link(browser, life_site):
    page = tb.open_tree(browser, life_site, 1280, 800)
    page.focus('.lng a[lang="fr"]')
    with page.expect_navigation():
        page.keyboard.press("Enter")
    page.wait_for_function("document.documentElement.lang === 'fr'")
    page.wait_for_function("document.activeElement.matches('.lng a[lang=en]')")
    assert page.evaluate("sessionStorage.getItem('wtid-set')") is None
    page.close()


@pytest.mark.parametrize(
    "lang,said",
    [
        (
            "en",
            "The tree could not load: check your connection, or reload the page in a few minutes.",
        ),
        (
            "fr",
            "Impossible de charger l'arbre : "
            "vérifiez votre connexion ou rechargez la page dans quelques minutes.",
        ),
    ],
)
def test_a_failed_taxa_file_says_what_to_do(browser, life_site, lang, said):
    page = browser.new_page()
    page.route("**/pool-taxa*", lambda r: r.abort())
    page.goto(f"{life_site}/tree.html?lang={lang}")
    page.wait_for_function("t => document.getElementById('status').textContent === t", arg=said)
    page.close()
