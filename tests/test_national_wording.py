"""The national pages say Canada: no BC outside the labels that are BC's own."""

import re

from what_to_id import page_identify, tree_page
from what_to_id.page_map import render_map

from .test_tree_page import write_site

# BC's own: its parks, S-ranks, introduced list, page, program, projection and the word picker
BC_ONLY = re.compile(
    r"BC Parks|BC parks?|BC S[123]\b|S[123]\b[^.]{0,40}\bin BC|[Ii]ntroduced to BC|BC Biodiversity"
    r"|BC Albers|7085\?'BC'|\"BC\":\"C\.-B\.\""
    r"|href=\"\.\./identify\.html\"[^>]*>BC<|<li><a[^>]*identify\.html[^>]*>BC</a></li>"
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
