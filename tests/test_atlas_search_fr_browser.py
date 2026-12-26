"""The national Photo search page under ?lang=fr in Chromium: what the English page says is said in
French, names and places stay as iNaturalist gives them, and the language links switch the page."""

import re

import pytest

from .test_atlas_search_province_browser import browser, open_page, site  # noqa: F401
from .test_map_leaderboard_fr_browser import STRINGS

SEARCH = "#q=a+bird&prov=Quebec&drop=47170:Fungi"
# the same in both languages: names, data, and the look-alike strip only BC's index fills
SHARED = {"What to ID", "Canada", "· Canada", "Pages", "Menu", "iNaturalist", "Français", "English"}
SHARED |= {"Lichens", "Dates", "Ontario", "Fungi", "ID the Gap", "openbiodiversity.ca"}
SHARED |= {"colourful mushrooms on moss", "1 km", "100 m", "10 m"}
DATA = """() => [...document.querySelectorAll('.card')].flatMap(c => [
    c.querySelector('.name').textContent, c.querySelector('.common').textContent,
    c.querySelector('img').alt, c.querySelector('.muted[data-raw]')?.textContent])"""
LEFT = "document.querySelector('#confirmed').remove()"


def test_every_line_of_the_page_is_french(open_page):  # noqa: F811
    en = open_page("search.html?lang=en" + SEARCH)
    fr = open_page("search.html?lang=fr" + SEARCH)
    words = []
    for page in (en, fr):
        page.evaluate(LEFT)
        data = set(page.evaluate(DATA))
        words.append(set(page.evaluate(STRINGS)) - data)
        page.keep = data
    assert en.keep == fr.keep
    left = {s for s in words[0] & words[1] if s not in SHARED}
    assert left == set()
    assert fr.evaluate("document.documentElement.lang") == "fr"
    assert fr.title() == "Recherche par photo"
    assert "faites depuis 2025 peuvent" in fr.locator("header .sub").inner_text()
    n = fr.locator(".card").count()
    assert fr.locator("#rh").inner_text() == f"Photos pour «\u00a0a bird\u00a0» ({n})"
    assert en.errors == [] and fr.errors == []


# what a plain search does not show: messages, filters, errors
SAID = [
    "Searching...",
    "Searching again with 1 picked photo...",
    "Search again with 3 picked photos",
    "Downloading search model, about 65 MB, once...",
    "Text search needs a search model. Downloading search model, about 65 MB, once, best on Wi-Fi. "
    "It then stays in this browser. A full species name or an observation link needs no download.",
    "Something went wrong: iNaturalist returned 503 while loading the photos.",
    "Taxon search failed: iNaturalist returned 503 for the taxon search.",
    "Observation 123 is not in the index. It may be new, or no longer need an ID.",
    "Photos like observation 123 (200)",
    "Photos like observation 123 and 2 picked photos (200)",
    'Photos matching "a bird" and 1 picked photo (200)',
    "None of the best 200 matches are inside your taxon filter. "
    "Name the taxon in your words instead.",
    "Left out: 1 no longer need an ID, 2 no longer returned by iNaturalist, "
    "3 outside the taxon filter.",
    "Identify 200 (IDs 1 to 200)",
    "Open in iNaturalist Identify (12)",
    "Open observation 123 on iNaturalist: Unidentified",
    "Something went wrong: Failed to fetch",
    "Something went wrong: Load failed",
    "Taxon search failed: NetworkError when attempting to fetch resource.",
    "No matching photos.",
    "No taxa found.",
    "No photo",
    "Unidentified",
    "Date unknown",
    "Place unknown",
]
OFFLINE = SAID.index("Something went wrong: Failed to fetch")
ENGLISH = r"\b(failed|fetch|wrong|the|of|with|and|not|no|search|open|left|your|returned|unknown)\b"


def test_messages_filters_and_errors_are_french_too(open_page):  # noqa: F811
    page = open_page("search.html?lang=fr" + SEARCH)
    said = page.evaluate("(a) => a.map(s => I18N.tr(s))", SAID)
    kept = [s for s in said if re.search(ENGLISH, s.replace("a bird", ""), re.I)]
    assert all(re.search(ENGLISH, s, re.I) for s in ("No photo", "Failed to fetch"))  # it can fail
    assert kept == [] and not set(said) & set(SAID)
    assert all(s[0] in "UL" and "la connexion a échoué" in s for s in said[OFFLINE : OFFLINE + 3])
    assert "«\u00a0a bird\u00a0» et 1 photo choisie (200)" in said[SAID.index(SAID[10])]
    assert said[12] == (
        "Retirées : 1 n'attend plus d'identification, 2 ne sont plus fournies par iNaturalist, "
        "3 hors du filtre de taxons."
    )


@pytest.mark.parametrize("lang", ["en", "fr"])
def test_common_names_are_asked_for_in_the_language_of_the_page(open_page, lang):  # noqa: F811
    page = open_page(f"search.html?lang={lang}#q=a+bird")
    with page.expect_request("https://api.inaturalist.org/v1/observations*") as asked:
        page.fill("#q", "a frog")
        page.press("#q", "Enter")
    assert ("locale=fr" in asked.value.url) == (lang == "fr")


def test_names_and_typed_words_are_never_translated(open_page):  # noqa: F811
    """Not every string in the dictionary is a label: a typed word or a place can be one too."""
    page = open_page("search.html?lang=fr#q=Family&drop=47170:Family")
    assert page.locator("#rh").inner_text().startswith("Photos pour «\u00a0Family\u00a0»")
    chip = page.locator(".chip").first  # in a closed fold
    assert chip.text_content().startswith("Sans Family")
    assert chip.locator("button").get_attribute("aria-label") == "Enlever le filtre Family"


def test_the_language_links_switch_the_page_and_keep_the_search(open_page):  # noqa: F811
    page = open_page("search.html?lang=en" + SEARCH, width=390)
    assert page.locator("#rh").inner_text().startswith('Photos matching "a bird"')
    page.locator(".lng a[lang=fr]").click()
    page.wait_for_function("document.documentElement.lang === 'fr'")
    page.wait_for_selector(".card")
    assert page.locator("#rh").inner_text().startswith("Photos pour «\u00a0a bird\u00a0»")
    assert "prov=Quebec" in page.url
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
