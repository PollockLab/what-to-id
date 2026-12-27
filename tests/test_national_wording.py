"""The national pages say Canada: no BC outside the labels that are BC's own."""

import re

from what_to_id import page_identify, page_nav, tree_page
from what_to_id.page_map import render_map

from .test_tree_page import write_site

# BC's own: its parks, S-ranks, page, program, projection and the word picker
BC_ONLY = re.compile(
    r"BC Parks|BC parks?|BC S[123]\b|S[123]\b[^.]{0,40}\bin BC|BC Biodiversity"
    r"|BC Albers|7085\?'BC'|7085\?'Introduced to BC, per iNaturalist'|\"BC\":\"C\.-B\.\""
    r"|href=\"(?:\.\./|bc/)identify\.html\"[^>]*>BC<|<li><a[^>]*identify\.html[^>]*>BC</a></li>"
    # with ROOT_IS_CANADA the menu items that lead to a BC page say so; French has a rule for them
    r"| \(BC\)</a>|\\\\\(BC\\\\\)"
    # the province tag of a BC park in the national picker
    r"|\+=', BC'"
)
COMMENT = re.compile(r"(?m)(?<![:\w])//[^\n]*|/\*.*?\*/", re.S)


def stray_bc(html):
    return re.findall(r".{0,40}\bBC\b.{0,20}", BC_ONLY.sub("", COMMENT.sub("", html)))


def test_the_national_map_has_no_stray_bc():
    html = render_map({"files": {}}, freeze=None, place_id=6712)
    assert not stray_bc(html)
    assert "fewest Canada Research Grade records" in html


def test_the_national_tree_has_no_stray_bc(tmp_path):
    write_site(tmp_path, place_id=6712)
    assert not stray_bc(tree_page.build(tmp_path).read_text())


def test_the_national_identify_has_no_stray_bc(monkeypatch):
    monkeypatch.setattr(page_identify, "PLACE_ID", 6712)
    html = page_identify.render("map.html")
    assert not stray_bc(html)
    assert "Counts every record in Canada" in html


def test_the_national_at_risk_wording_names_n_ranks_not_bc_s_ranks():
    html = render_map({"files": {}}, freeze=None, place_id=6712) + page_nav.explain("Canada")
    assert "ranked N1-N3 by NatureServe Canada" in html
    assert "N1-N2, then N3" in html
    # the script holds BC's wording behind the place test, so only the branch BC takes is dropped
    national = re.sub(r"META\.place_id===7085\?'[^']*'", "", COMMENT.sub("", html))
    assert not re.findall(r".{0,30}\bS[123]\b.{0,20}|in BC", national.replace("in BC<", ""))
    bc = render_map({"files": {}}, freeze=None, place_id=7085) + page_nav.explain("BC")
    assert "listed in Canada or BC S1-S3" in bc and "BC S1-S2, then BC S3" in bc


def identify_html(monkeypatch, place_id):
    monkeypatch.setattr(page_identify, "PLACE_ID", place_id)
    return page_identify.render("map.html")


def test_the_national_identify_at_risk_wording_has_english_and_french(monkeypatch):
    html = identify_html(monkeypatch, 6712)
    tip = "A species at risk, listed in Canada or ranked N1-N3 by NatureServe Canada."
    chip = "Species at risk, listed in Canada or ranked N1-N3 by NatureServe Canada"
    assert f'"threatened":["{tip}"' in html
    assert chip in html
    # French keys on the English text, so each national string needs its own entry
    assert f'"{tip}":"Une espèce en péril, inscrite au Canada ou classée N1 à N3 par' in html
    assert f'"{chip}. Click to pick, again to leave out, again to clear.":"Espèces en péril' in html
    # the BC wording stays only as the branch and French keys BC takes
    assert "Canada S1" not in html and "or Canada S" not in html
    assert not re.findall(r'"threatened":\["[^"]*(?:\bS[123]\b|in BC)', html)


def test_the_bc_identify_at_risk_wording_is_unchanged(monkeypatch):
    html = identify_html(monkeypatch, 7085)
    assert '"threatened":["A species at risk, listed in Canada or BC S1-S3."' in html
    assert "Une espèce à risque, inscrite au Canada ou classée S1-S3 en C.-B." in html


def test_the_national_introduced_wording_names_canada_in_english_and_french(monkeypatch):
    html = identify_html(monkeypatch, 6712)
    tip = "A species introduced to Canada, per iNaturalist."
    chip = "Introduced to Canada, per iNaturalist"
    assert f'"introduced":["{tip}"' in html
    assert chip in html
    assert f'"{tip}":"Une espèce introduite au Canada, selon iNaturalist."' in html
    assert (
        f'"{chip}. Click to pick, again to leave out, again to clear.":"Introduite au Canada'
        in html
    )
    bc = identify_html(monkeypatch, 7085)
    assert '"introduced":["A species introduced to BC, per iNaturalist."' in bc
    assert '"A species introduced to BC, per iNaturalist.":"Une espèce introduite en C.-B.' in bc


def test_the_national_how_it_works_says_canada_and_labels_what_stays_bcs(monkeypatch):
    from what_to_id import terms_page

    for module in (terms_page, page_identify):  # one place per build: its About is Identify's
        monkeypatch.setattr(module, "PLACE_ID", 6712)
    html = terms_page.render()
    # BC's own: its pages' views, and the photo-space sample and evaluation it was measured on
    own = re.compile(r"(?:Confused pairs|Photo space) \(BC\)|BC sample|evaluation is BC only")
    assert not stray_bc(own.sub("", html))
    assert "every iNaturalist observation in Canada" in html and "British Columbia" not in html
    assert "scripts/at_risk_ca_taxa.py" in html and "ranks it N1 or N2" in html
    assert '<dt id="all-of-bc">All of Canada</dt>' in html
    # Canada's Identify has no steps row: the guide has them all, in both languages
    assert "<li>Sign in on Identify, so your IDs count for the project.</li>" in html
    assert html.count("come back here after") == html.count("puis revenez ici") == 1
    assert "Connectez-vous pour que vos identifications comptent" in html
    for module in (terms_page, page_identify):
        monkeypatch.setattr(module, "PLACE_ID", 7085)
    html = terms_page.render()
    assert "every iNaturalist observation in British Columbia" in html and "(BC)" not in html
    assert "scripts/at_risk_bc_taxa.py" in html and '<dt id="all-of-bc">All of BC</dt>' in html
    assert "count for the project" not in html  # BC's Identify keeps its own steps row
