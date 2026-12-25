"""The Leaderboard page takes its place and region words from the build's PLACE_ID."""

import json
import re

from what_to_id import page_leaderboard


def config(html):
    return json.loads(re.search(r"var LEADERBOARD_CONFIG=(.*?);</script>", html).group(1))


def place(html):
    return config(html)["place"]


def test_bc_build_is_the_bc_board():
    html = page_leaderboard.render()
    assert place(html) == 7085 and "return prov(S.v)?S.v:'British Columbia';" in html
    assert "__REGION_LONG__" not in html
    assert 'id="prov"' not in html and "provs" not in config(html)


def test_canada_build_is_the_canada_board(monkeypatch):
    monkeypatch.setattr(page_leaderboard, "PLACE_ID", 6712)
    html = page_leaderboard.render()
    assert place(html) == 6712 and "return prov(S.v)?S.v:'Canada';" in html
    assert "__REGION_LONG__" not in html
    # British Columbia only as a pick, with its iNaturalist place, and as a word to put in French
    assert ["British Columbia", 7085] in config(html)["provs"] and 'id="prov"' in html
    words = html.replace(json.dumps(config(html)), "")
    assert "British Columbia" not in words.replace('"British Columbia":"Colombie-Britannique"', "")
