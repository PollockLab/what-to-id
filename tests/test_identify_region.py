"""Identify's copy names its region: BC unchanged, Canada with no BC wording."""

import re
from pathlib import Path

from what_to_id import page_identify

TOKEN = r"__(?:REGION|FR|IN_FR|OF_FR)\w*__"


def render(monkeypatch, place):
    monkeypatch.setattr(page_identify, "PLACE_ID", place)
    return page_identify.render("map.html")


def test_bc_copy_unchanged(monkeypatch):
    html = render(monkeypatch, 7085)
    assert "BC records with photos need an ID" in html and "in British Columbia" in html
    assert "en C.-B." in html and '"bc": true' in html and not re.search(TOKEN, html)
    assert '<link rel="preconnect" href="https://static.inaturalist.org">' in html


def test_canada_has_no_bc_copy(monkeypatch):
    html = render(monkeypatch, 6712)
    assert "Canada records with photos need an ID" in html
    # "British Columbia" alone is one of Where's provinces (the French dictionary's key)
    assert "in British Columbia" not in html and "au Canada" in html
    assert '"bc": false' in html and not re.search(TOKEN, html)
    assert '<link rel="preconnect" href="https://static.inaturalist.org">' in html
    # the shared map pieces (user box, glossary) still say "in BC"; this page's own copy does not
    assert not re.search(r"\bBC records|· BC\b", html)
    assert "not built yet" not in html  # no developer note on canada/
    # no How it works row (the menu has it) and no link to BC (Where's province pick has it)
    assert 'id="intro"' not in html and "$('intro')" not in html
    assert "rgn" not in html and 'href="../identify.html"' not in html


def test_bc_has_no_canada_top(monkeypatch):
    html = render(monkeypatch, 7085)
    assert 'class="lede"' not in html and '<details id="intro" class="intro">' in html
    assert '<a class="rgnl" href="canada/identify.html"' in html and "Canada (preview)" in html


def test_root_stays_the_approved_bc_page(monkeypatch):
    """The approved BC root first screen: fail if a piece of it goes or the root stops being BC."""
    html = render(monkeypatch, 7085)
    assert '"bc": true' in html and "BC records with photos need an ID" in html
    for el in (
        "cats",
        "mix",
        "bar",
        "bwhat",
        "bwhen",
        "bwhere",
        "bwho",
        "tabs",
        "sortb",
        "setb",
        "batch",
        "grid",
    ):
        assert f'id="{el}"' in html, el
    assert (
        "risk:['At risk'" in html and "inv:['Introduced'" in html
    )  # the two toggles beside the tabs


def test_deploy_builds_the_root_from_bc():
    steps = (
        Path(__file__)
        .parents[1]
        .joinpath(".github/workflows/map.yml")
        .read_text()
        .split("\n      - ")
    )
    # only the steps that run while ROOT_IS_CANADA is unset: the flip builds Canada at the root
    root = [
        s
        for s in steps
        if re.search(r"page_identify --out _site(?!/)", s) and "ROOT_IS_CANADA == 'true'" not in s
    ]
    assert root, "no step builds the root identify.html"
    assert not [s for s in root if "WHAT_TO_ID_PLACE_ID" in s], (
        "the root identify.html must be the BC build"
    )


def test_phones_find_the_region_link_in_the_menu(monkeypatch):
    html = render(monkeypatch, 7085)
    assert '<ul id="hmenu" hidden><li class="rgnm"><a href="canada/identify.html"' in html


def test_canada_links_root_only_pages_from_every_place_it_writes_them(monkeypatch):
    """The toggletips' More links sit in the glossary JSON, not in an href: Canada's own terms.html,
    the BC-only pages one up."""
    html = render(monkeypatch, 6712)
    assert '"terms.html#' in html and '"../terms.html#' not in html
    assert '"../confusion.html' in html and '"confusion.html' not in html
    monkeypatch.setenv("NATIONAL_CONFUSION", "true")  # Canada's Confused pairs was built
    html = render(monkeypatch, 6712)
    assert '"confusion.html' in html and '"../confusion.html' not in html
    assert '"terms.html#' in render(monkeypatch, 7085)  # BC's own root page


def test_an_abbreviation_that_ends_a_sentence_keeps_one_period():
    assert page_identify.fill_region("vu __IN_FR__. Puis", True) == "vu en C.-B. Puis"
    assert page_identify.fill_region("vu __IN_FR__. Puis", False) == "vu au Canada. Puis"
    src = Path(page_identify.__file__).parent
    for name in ("identify_assets/identify_fr.js", "map_assets/map_fr.js"):
        words = (src / name).read_text()
        # the sentence's period is written after the token, not left to the abbreviation
        assert not re.search(r"__(?:FR|IN_FR|OF_FR)__ [A-ZÀ-Ü]", words), name
        for bc in (True, False):
            assert ".." not in page_identify.fill_region(words, bc).replace("...", ""), name
