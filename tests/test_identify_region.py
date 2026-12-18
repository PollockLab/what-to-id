"""Identify's copy names its region: BC unchanged, Canada with no BC wording."""

import re

from what_to_id import page_identify

TOKEN = r"__(?:REGION|FR|IN_FR|OF_FR)\w*__"


def render(monkeypatch, place):
    monkeypatch.setattr(page_identify, "PLACE_ID", place)
    return page_identify.render("map.html")


def test_bc_copy_unchanged(monkeypatch):
    html = render(monkeypatch, 7085)
    assert "BC records with photos need an ID" in html and "in British Columbia" in html
    assert "en C.-B." in html and '"bc": true' in html and not re.search(TOKEN, html)


def test_canada_has_no_bc_copy(monkeypatch):
    html = render(monkeypatch, 6712)
    assert "Canada records with photos need an ID" in html
    assert "British Columbia" not in html and "au Canada" in html
    assert '"bc": false' in html and not re.search(TOKEN, html)
    # the shared map pieces (user box, glossary) still say "in BC"; this page's own copy does not
    assert not re.search(r"\bBC records|· BC\b", html)
    assert (
        "look-alike lists for Canada are not built yet" in html and "construites au Canada." in html
    )
