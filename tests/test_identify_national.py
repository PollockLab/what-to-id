"""The national Identify page: level tabs once a record has a level, and Canada's status lists."""

import gzip
import json
from pathlib import Path

from what_to_id import page_identify, page_nav, taxonomy


def config(html):
    start = html.index('{"map"')
    return json.JSONDecoder().raw_decode(html[start:])[0]


def test_unlevelled_pool_shows_all_needing_id_alone():
    levels = config(page_identify.render("map.html", levelled=False))["levels"]
    assert [lv[0] for lv in levels] == [page_identify.ALL_TAB[0]]
    assert len(config(page_identify.render("map.html"))["levels"]) == len(page_identify.LEVELS) + 1


def test_the_explore_probe_follows_the_link_not_a_bare_name(monkeypatch):
    # the national site builds its own explore.html; the probe reads the link either way
    assert "fetch(XM.getAttribute('href')" in page_identify.render("map.html")
    monkeypatch.setattr(page_identify, "PLACE_ID", 6712)
    html = page_identify.render("map.html")
    assert "fetch('explore.html'" not in html
    assert 'href="explore.html?view=map"' in html
    assert f"{page_nav.bc_base()}explore.html" not in html


def test_levelled_reads_the_first_file(tmp_path):
    def first(total):
        f = tmp_path / "first.bin"
        f.write_bytes(gzip.compress(json.dumps({"s": {"": {"total": total}}}).encode()))
        return f

    assert not page_identify._levelled(first([9, 0, 0, 0, 0, 0]))  # level 0 only: no embeddings
    assert page_identify._levelled(first([9, 0, 0, 1, 0, 0]))


def test_canada_lists_ship_beside_bcs():
    here = Path(taxonomy.__file__).parent
    for name in ("at_risk_ca_taxa.json", "invasive_ca_taxa.json"):
        doc = json.loads((here / name).read_text())
        assert "6712" in doc["source"] and doc["taxa"], name
    tiers = {t[1] for t in json.loads((here / "at_risk_ca_taxa.json").read_text())["taxa"]}
    assert tiers <= {1, 2, 3}
