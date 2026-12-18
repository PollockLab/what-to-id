"""The Leaderboard page takes its place and region words from the build's PLACE_ID."""

import json
import re

from what_to_id import page_leaderboard


def place(html):
    return json.loads(re.search(r"var LEADERBOARD_CONFIG=(.*?);</script>", html).group(1))["place"]


def test_bc_build_is_the_bc_board():
    html = page_leaderboard.render()
    assert place(html) == 7085 and "identifiers in British Columbia, " in html
    assert "__REGION_LONG__" not in html


def test_canada_build_is_the_canada_board(monkeypatch):
    monkeypatch.setattr(page_leaderboard, "PLACE_ID", 6712)
    html = page_leaderboard.render()
    assert place(html) == 6712 and "identifiers in Canada, " in html
    assert "British Columbia" not in html and "__REGION_LONG__" not in html
